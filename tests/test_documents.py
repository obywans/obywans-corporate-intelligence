import io

def make_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 10 50 Td ({text}) Tj ET".encode()
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 100]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer<</Root 1 0 R/Size %d>>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)


PDF = make_pdf("Shareholder register")


def up(client, h, inv, name, data, ct):
    return client.post(f"/api/investigations/{inv}/documents", files={"file": (name, io.BytesIO(data), ct)}, headers=h)


def test_text_upload(client, analyst, inv):
    r = up(client, analyst, inv, "note.txt", b"Alpha owns 40% of Beta.", "text/plain")
    assert r.status_code == 201 and r.json()["chars"] == 23 and len(r.json()["sha256"]) == 64
    text = client.get(f"/api/documents/{r.json()['id']}/text", headers=analyst).json()["text"]
    assert "Alpha owns 40%" in text


def test_pdf_extraction(client, analyst, inv):
    r = up(client, analyst, inv, "reg.pdf", PDF, "application/pdf")
    assert r.status_code == 201, r.text
    assert "Shareholder register" in client.get(f"/api/documents/{r.json()['id']}/text", headers=analyst).json()["text"]


def test_rejects_bad_files(client, analyst, viewer, inv):
    assert up(client, analyst, inv, "x.exe", b"MZ", "application/octet-stream").status_code == 415
    assert up(client, analyst, inv, "empty.txt", b"   ", "text/plain").status_code == 422
    assert up(client, analyst, inv, "bad.pdf", b"not a pdf", "application/pdf").status_code == 422
    assert up(client, viewer, inv, "n.txt", b"hello", "text/plain").status_code == 403
    assert up(client, analyst, 9999, "n.txt", b"hello", "text/plain").status_code == 404
