"""Mimi quiet processing and the 44.1 kHz subset of the project KU100 renderer."""
import math
from pathlib import Path

import numpy as np
from scipy import ndimage, signal

SR = 44100


def _nf_grid():
    with np.load(Path(__file__).with_name("nf025_44100.npz"), allow_pickle=False) as data:
        return data["grid"], data["ears"]


def _pressure(radius, az, ears):
    # Sridhar & Choueiri (AES 149), eqs. 18-20, with the log expressed
    # symmetrically to avoid 0/0 at the ipsilateral pole. Units are cm.
    rho = radius / np.abs(ears)
    cosine = np.sin(np.deg2rad(az)) * np.sign(ears)
    d = np.sqrt(rho**2 + 1 - 2 * rho * cosine)
    return 2 / d - np.log1p(2 / (rho - 1 + d))


def spatialize(x, az, radius, to):
    end_az, end_radius = to if to is not None else (az, radius)
    grid, ears = _nf_grid()
    # Round only to the spacing of the measured grid. Follow the shorter arc.
    first = round(az)
    delta = (round(end_az) - first + 180) % 360 - 180
    steps = max(abs(delta), math.ceil(abs(end_radius - radius)))
    if steps == 0:
        h = grid[first % 360]
        gains = _pressure(radius, first, ears) / _pressure(25, first, ears)
        return np.column_stack([signal.fftconvolve(x, ear) for ear in h]) * gains

    # Crossfade adjacent responses on the input timeline. The weights sum to
    # one, and the convolution tails overlap even at the end of a phrase.
    stereo = np.zeros((len(x) + grid.shape[-1] - 1, 2))
    u = np.linspace(0, 1, len(x))
    phase = steps * u**2 * (3 - 2 * u)
    for i in range(steps + 1):
        start, stop = np.searchsorted(phase, [i - 1, i + 1])
        if start == stop:
            continue
        angle = first + i * delta / steps
        r = radius + i * (end_radius - radius) / steps
        gains = _pressure(r, angle, ears) / _pressure(25, angle, ears)
        lo = math.floor(angle)
        frac = angle - lo
        h = (1 - frac) * grid[lo % 360] + frac * grid[(lo + 1) % 360]
        part = x[start:stop] * (1 - np.abs(phase[start:stop] - i))
        for ch in range(2):
            y = signal.oaconvolve(part, h[ch])
            stereo[start:start + len(y), ch] += gains[ch] * y
    return stereo


def tone(x, hz, db, q):
    a = 10**(db/40)
    w = 2*np.pi*hz/SR
    c = -2*np.cos(w)
    k = np.sin(w)/(2*q)
    return signal.lfilter([1+k*a,c,1-k*a], [1+k/a,c,1-k/a], x)


def gain(db):
    return 10**(db/20)


def env(x, ms):
    return np.sqrt(np.maximum(0,ndimage.uniform_filter1d(x*x,round(ms*SR/1000))))


def level(x):
    return 20*np.log10(x+1e-10)


def process(y,target,de_ess=1.):
    near = y[:,np.argmax(np.sum(y*y,axis=0))]
    # Linked, short de-esser: no change of direction during an 's'.
    hf = signal.sosfilt(signal.butter(2,5200,btype='highpass',fs=SR,output='sos'), near)
    loud = level(env(near, 30))
    db = np.percentile(loud, 90)
    sibilance = level(env(hf, 12))
    cut = np.clip((sibilance-db+6)*.58,0,6)
    cut = ndimage.uniform_filter1d(cut,round(.011*SR))
    y *= gain(-cut*de_ess)[:,None]
    y = np.column_stack([tone(v,10500,-3.5,2.6) for v in y.T])
    rms = env(y[:,np.argmax(np.sum(y*y,axis=0))],50)
    on = rms>np.max(rms)*.066
    ref = np.sqrt(np.mean(rms[on]**2))
    y *= gain(target) / ref
    return y


def prepare_audio(x):
    x = signal.sosfilt(signal.butter(2,78,fs=SR,btype="highpass",output="sos"),x)
    x *= gain(np.interp(level(env(x,35)),[-90,-76,-61],[-22,-14,0]))
    for freq, db, q in ((255, .45, .8), (2150, -1.4, 1.3), (7300, -1.1, .9)):
        x = tone(x, freq, db, q)
    return signal.resample_poly(x, 21, 20)


def remove_tone(x, amount=1.):
    # Detect clearly periodic syllables via short-lag autocorrelation.
    N=1920
    fft=dict(fs=SR,nperseg=N,noverlap=N-192)
    f,t,z=signal.stft(x,**fft)
    power=abs(z)**2
    ac=np.fft.irfft(power*(f<5000)[:,None],axis=0)
    scores=(ac[round(SR/490):round(SR/145)]/np.maximum(ac[:1],1e-13))
    harmonic=scores.max(axis=0)
    # Fractional masks do not replace or synthesize any of the recording.
    prob=ndimage.gaussian_filter1d(np.interp(harmonic,[.28,.55,.88],[0,0.89,1]),1.05)
    mag=np.sqrt(power)
    bed=ndimage.median_filter(mag,size=(13,1))
    bed=ndimage.gaussian_filter(bed,(2.3,1.5))
    floor=np.maximum(bed,1e-8)
    comp=ndimage.gaussian_filter(np.clip(np.log(np.maximum(mag,1.e-8)/floor),0.,4.8),(.48,.9))
    w=np.interp(f,[0,500,1500,3200,5000],[1.12,1.07,.92,.72,0])
    reduction=comp*prob*w[:,None]*amount
    new=z*np.exp(-reduction)
    # Recover part of the vowel level, with a conservative maximum.
    p1=ndimage.gaussian_filter1d(np.sum(abs(new)**2,axis=0),3.5)
    p0=ndimage.gaussian_filter1d(power.sum(axis=0),3.5)
    boost=np.clip((p0/(p1+1e-13))**.34,1,3.2)
    return signal.istft(new*boost,**fft)[1][:len(x)]
