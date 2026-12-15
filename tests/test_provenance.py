"""Provenance checks (C2PA Content Credentials, metadata labels, Stable Diffusion watermark).

C2PA tests sign real MP4s with a throw-away test certificate chain, so they run offline.  They need
``c2pa-python`` and ``cryptography`` and are skipped otherwise.
"""
import datetime
import json
import shutil

import numpy as np
import pytest

from sentinel import provenance
from sentinel.synthetic import write_clip

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg not installed")
    return write_clip(tmp_path_factory.mktemp("prov") / "clip.mp4", 6, 25, (320, 240), bpm=70, with_audio=True)


@pytest.fixture(scope="module")
def signer():
    c2pa = pytest.importorskip("c2pa")
    pytest.importorskip("cryptography")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    def name(cn):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn),
                          x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Sentinel Test")])

    def usage(sign, cert_sign):
        return x509.KeyUsage(digital_signature=sign, content_commitment=False, key_encipherment=False,
                             data_encipherment=False, key_agreement=False, key_cert_sign=cert_sign,
                             crl_sign=cert_sign, encipher_only=False, decipher_only=False)

    now = datetime.datetime.now(datetime.timezone.utc)
    ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    ca = (x509.CertificateBuilder().subject_name(name("Test Root CA")).issuer_name(name("Test Root CA"))
          .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
          .add_extension(usage(False, True), critical=True).sign(ca_key, hashes.SHA256()))
    leaf = (x509.CertificateBuilder().subject_name(name("Test Generator")).issuer_name(ca.subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(usage(True, False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    chain = leaf.public_bytes(serialization.Encoding.PEM) + ca.public_bytes(serialization.Encoding.PEM)
    pkey = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())
    s = c2pa.Signer.from_info(c2pa.C2paSignerInfo(alg=b"es256", sign_cert=chain, private_key=pkey, ta_url=None))

    def sign(src, dst, source_type):
        manifest = {"claim_generator_info": [{"name": "test generator", "version": "1"}], "title": "t",
                    "assertions": [{"label": "c2pa.actions", "data": {"actions": [{
                        "action": "c2pa.created",
                        "digitalSourceType": f"http://cv.iptc.org/newscodes/digitalsourcetype/{source_type}"}]}}]}
        with open(src, "rb") as fs, open(dst, "wb") as fd:
            c2pa.Builder.from_json(json.dumps(manifest)).sign(s, "video/mp4", fs, fd)
        return dst
    return sign


def test_unlabelled_clip_reports_none(clip):
    r = provenance.check_provenance(clip)
    assert r["status"] == "none" and r["evidence"] == [] and r["c2pa"] is None
    assert "does NOT mean the video is real" in r["summary"]
    assert r["watermark"]["stable_diffusion"]["detected"] is False


def test_c2pa_ai_label_is_detected(clip, signer, tmp_path):
    r = provenance.check_provenance(signer(clip, tmp_path / "ai.mp4", "trainedAlgorithmicMedia"))
    assert r["status"] == "ai"
    assert r["c2pa"]["ai_generated"] and r["c2pa"]["validation_state"] in ("Valid", "Trusted")
    assert r["evidence"][0]["source"] == "C2PA Content Credentials"


def test_tampered_c2pa_still_flags_ai_but_reports_broken_signature(clip, signer, tmp_path):
    f = signer(clip, tmp_path / "ai.mp4", "trainedAlgorithmicMedia")
    with open(f, "r+b") as fh:                                      # flip bytes inside the video data
        fh.seek(-4000, 2)
        chunk = bytearray(fh.read(64))
        fh.seek(-4000, 2)
        fh.write(bytes(b ^ 0xFF for b in chunk))
    r = provenance.check_provenance(f)
    assert r["status"] == "ai" and r["c2pa"]["validation_state"] == "Invalid"
    assert r["c2pa"]["validation_failures"]


def test_camera_claim_is_not_treated_as_ai(clip, signer, tmp_path):
    r = provenance.check_provenance(signer(clip, tmp_path / "cam.mp4", "digitalCapture"))
    assert r["status"] == "camera" and r["evidence"] == []
    assert "not proof" in r["summary"]


@needs_ffmpeg
def test_metadata_label_is_detected(clip, tmp_path):
    import subprocess
    out = tmp_path / "tagged.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(clip), "-c", "copy", "-metadata",
                    "comment=Generated by Sora", str(out)], check=True)
    r = provenance.check_provenance(out)
    assert r["status"] == "ai" and any("sora" in h.lower() for h in r["metadata_hits"])


def test_stable_diffusion_watermark_detected_on_lossless_frames(tmp_path):
    cv2 = pytest.importorskip("cv2")
    imwm = pytest.importorskip("imwatermark")
    enc = imwm.WatermarkEncoder()
    enc.set_watermark("bits", provenance.SD_WATERMARK_BITS.tolist())
    rng = np.random.default_rng(0)
    base = cv2.GaussianBlur(rng.integers(0, 255, (256, 256, 3), dtype=np.uint8), (0, 0), 3)
    out = tmp_path / "wm.avi"                                       # lossless FFV1 keeps the watermark
    w = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"FFV1"), 25, (256, 256))
    if not w.isOpened():
        pytest.skip("FFV1 writer unavailable")
    for _ in range(20):
        w.write(enc.encode(base.copy(), "dwtDct"))
    w.release()
    r = provenance.stable_diffusion_watermark(out)
    assert r["checked"] and r["detected"], r
