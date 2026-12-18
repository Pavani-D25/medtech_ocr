"""Simple page cleaning: deskew, contrast (CLAHE), binarisation (Otsu)."""
import cv2
import numpy as np


def _profile_score(inv, angle):
    h, w = inv.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    rows = cv2.warpAffine(inv, m, (w, h), flags=cv2.INTER_NEAREST).sum(axis=1, dtype=np.float64)
    return float(np.sum(np.diff(rows) ** 2))


def estimate_skew(gray, max_deg=5.0):
    """Skew angle (degrees) maximising the sharpness of the horizontal projection profile.

    Coarse 0.5 deg search then 0.1 deg refinement on a ~1000 px wide copy, so the
    result does not depend on render DPI.
    """
    scale = 1000 / gray.shape[1]
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    inv = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    coarse = max(np.arange(-max_deg, max_deg + 0.01, 0.5), key=lambda a: _profile_score(inv, a))
    fine = max(np.arange(coarse - 0.5, coarse + 0.51, 0.1), key=lambda a: _profile_score(inv, a))
    return round(float(fine), 2)


def deskew(gray):
    angle = estimate_skew(gray)
    if abs(angle) < 0.1:
        return gray, angle
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    out = cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=255)
    return out, angle


def clean(in_png, out_png):
    """Write the cleaned image; return the applied deskew angle."""
    gray = cv2.imread(str(in_png), cv2.IMREAD_GRAYSCALE)
    gray, angle = deskew(gray)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    cv2.imwrite(str(out_png), binary)
    return angle
