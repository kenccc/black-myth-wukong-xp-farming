"""Where am I? Matches the live view against pictures of known places."""
import cv2
import numpy as np

W, H = 640, 360
_sift = cv2.SIFT_create(nfeatures=700, contrastThreshold=0.015)
_clahe = cv2.createCLAHE(3.0, (8, 6))
_flann = cv2.FlannBasedMatcher({"algorithm": 1, "trees": 4}, {"checks": 40})


def _mask():
    m = np.full((H, W), 255, np.uint8)
    cv2.rectangle(m, (0, 235), (155, H), 0, -1)         # items, health
    cv2.rectangle(m, (560, 235), (W, H), 0, -1)         # spells
    cv2.rectangle(m, (510, 300), (W, H), 0, -1)
    cv2.rectangle(m, (540, 0), (W, 40), 0, -1)          # XP bar
    cv2.rectangle(m, (515, 155), (W, 180), 0, -1)       # pickup lines
    cv2.rectangle(m, (265, 140), (385, H), 0, -1)       # the character
    return m


MASK = _mask()


def features(img):
    g = cv2.cvtColor(cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    kp, de = _sift.detectAndCompute(_clahe.apply(g), MASK)
    if de is None or len(kp) < 8:
        return np.zeros((0, 2), np.float32), np.zeros((0, 128), np.float32)
    return np.float32([k.pt for k in kp]), de


def match(live, ref):
    """-> (inliers, dx, scale). dx > 0: the known view lies to the right of the
    current one. scale > 1: we are further ahead than the known view."""
    (p, d), (q, e) = live, ref
    if len(p) < 8 or len(q) < 8:
        return 0, 0.0, 1.0
    a, b = [], []
    for pair in _flann.knnMatch(d, e, k=2):
        if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance:
            a.append(p[pair[0].queryIdx])
            b.append(q[pair[0].trainIdx])
    if len(a) < 8:
        return 0, 0.0, 1.0
    a, b = np.float32(a), np.float32(b)
    M, inl = cv2.estimateAffinePartial2D(b, a, method=cv2.RANSAC, ransacReprojThreshold=6, maxIters=800)
    if M is None:
        return 0, 0.0, 1.0
    n = int(inl.sum())
    s = float(np.hypot(M[0, 0], M[1, 0]))
    rot = abs(np.degrees(np.arctan2(M[1, 0], M[0, 0])))
    if n < 8 or not 0.4 < s < 2.5 or rot > 12:
        return 0, 0.0, 1.0
    c = M @ np.array([W / 2, H * 0.4, 1])
    return n, float(c[0] - W / 2), s
