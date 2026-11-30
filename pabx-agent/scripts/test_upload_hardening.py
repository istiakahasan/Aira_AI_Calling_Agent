import io, os, sys
os.environ["UPLOAD_DIR"] = "/tmp/up_test"; os.environ["MAX_UPLOAD_MB"] = "1"
from fastapi import FastAPI
from fastapi.testclient import TestClient
from api.routers.upload import router, files_router
app = FastAPI(); app.include_router(router, prefix="/api"); app.include_router(files_router)
c = TestClient(app)
ok = []
def check(name, cond): ok.append(cond); print(("PASS " if cond else "FAIL ") + name)
png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
r = c.post("/api/upload", files={"file": ("a.png", png, "image/png")}); check("png accepted", r.status_code == 200)
url = r.json()["url"]; name = url.rsplit("/", 1)[1]
g = c.get("/uploads/" + name); check("download is attachment + nosniff", g.status_code == 200 and g.headers["x-content-type-options"] == "nosniff" and "attachment" in g.headers.get("content-disposition", "") and g.headers["content-type"] == "application/octet-stream")
check("html rejected", c.post("/api/upload", files={"file": ("x.html", b"<script>alert(1)</script>", "text/html")}).status_code == 415)
check("svg rejected", c.post("/api/upload", files={"file": ("x.svg", b"<svg onload=alert(1)>", "image/svg+xml")}).status_code == 415)
check("php rejected", c.post("/api/upload", files={"file": ("x.php", b"<?php ?>", "text/plain")}).status_code == 415)
check("html renamed .png rejected (magic bytes)", c.post("/api/upload", files={"file": ("x.png", b"<html><script>1</script>", "image/png")}).status_code == 415)
check("double extension .png.html rejected", c.post("/api/upload", files={"file": ("x.png.html", png, "image/png")}).status_code == 415)
check("empty file rejected", c.post("/api/upload", files={"file": ("e.png", b"", "image/png")}).status_code == 415)
check("too big rejected (413)", c.post("/api/upload", files={"file": ("b.png", png + b"0" * (1024 * 1024 + 10), "image/png")}).status_code == 413)
check("path traversal name 404", c.get("/uploads/..%2f..%2fetc%2fpasswd").status_code == 404 and c.get("/uploads/passwd").status_code == 404)
check("unknown name 404", c.get("/uploads/" + "0" * 32 + ".png").status_code == 404)
left = sorted(os.listdir("/tmp/up_test"))
check("only the one good file stored (rejected files cleaned up)", left == [name], ) or print(left)
sys.exit(0 if all(ok) else 1)
