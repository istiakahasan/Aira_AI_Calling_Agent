from fastapi import FastAPI

from api.routers.chat import router as chat_router
from api.routers.documents import router as documents_router
from api.routers.admin import router as admin_router, public_router as admin_public_router
from api.routers.billing import router as ops_router
from api.routers.usage import router as usage_router
from api.routers.dialer import router as dialer_router
from api.auth import require_admin
from api.ops_auth import require_ops
from fastapi import Depends
from api.routers.upload import router as upload_router, files_router as upload_files_router
from api.routers.voice import router as voice_router
from api.routers.voice_stream import router as voice_stream_router

from fastapi.staticfiles import StaticFiles
import os


from fastapi.middleware.cors import CORSMiddleware

def create_app() -> FastAPI:
	docs_on = os.getenv("API_DOCS") == "1"
	app = FastAPI(
		title="upay MTB Islamic DPS API",
		version="1.0.0",
		docs_url="/docs" if docs_on else None, redoc_url=None, openapi_url="/openapi.json" if docs_on else None,
		description="Minimal chat API backed by the upay LangGraph agent.",
	)

	# Only the admin panel's own address may call this API from a browser (ALLOWED_ORIGINS, comma separated). The default is NOBODY: it used to be "*"
	# with credentials. Logins use a bearer header, not cookies, so credentials are off.
	allowed_origins_env = os.getenv("ALLOWED_ORIGINS", "")
	allowed_origins = [origin.strip().rstrip("/") for origin in allowed_origins_env.split(",") if origin.strip() and origin.strip() != "*"]

	app.add_middleware(
		CORSMiddleware,
		allow_origins=allowed_origins,
		allow_credentials=False,
		allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
		allow_headers=["Authorization", "Content-Type"],
	)

	# knowledge-base management: NOT for the company admin. Reachable only with the ops key, at /api/ops/documents (for the central site)
	app.include_router(documents_router, prefix="/api/ops", dependencies=[Depends(require_ops)])
	app.include_router(admin_public_router, prefix="/api")
	app.include_router(admin_router, prefix="/api")
	app.include_router(ops_router, prefix="/api")      # key-protected, for the central super-admin site
	app.include_router(usage_router, prefix="/api")    # company admin: minutes and summaries, no money
	app.include_router(dialer_router, prefix="/api")
	# File upload is OFF by default: the agent never reads an uploaded file, so an open endpoint was only a risk. ENABLE_UPLOADS=1 turns it on (limited, see upload.py).
	if os.getenv("ENABLE_UPLOADS", "0") == "1":
		app.include_router(upload_router, prefix="/api")
		app.include_router(upload_files_router)
	# The public web chat and web voice (they spend Gemini tokens and have no login) are OFF: only the admin panels are public. ENABLE_PUBLIC_CHAT=1 turns them
	# on again (also start the `frontend` service: docker compose --profile public-chat up -d frontend).
	if os.getenv("ENABLE_PUBLIC_CHAT", "0") == "1":
		app.include_router(chat_router, prefix="/api")
		app.include_router(voice_router, prefix="/api")
		app.include_router(voice_stream_router, prefix="/api")

	
	
	@app.get("/api/test-llm", dependencies=[Depends(require_admin)])      # was open to everyone and spent Gemini tokens for anybody
	def test_llm():
		try:
			from langchain_google_genai import ChatGoogleGenerativeAI
			from agent.config import GEMINI_API_KEY, GEMINI_MODEL
			
			llm = ChatGoogleGenerativeAI(
				model=GEMINI_MODEL,
				api_key=GEMINI_API_KEY,
				temperature=0.0,
				top_p=0.9,
			)
			res = llm.invoke("Hello, are you there?")
			return {
				"status": "success", 
				"response": res.content, 
				"model": GEMINI_MODEL, 
				"key_configured": bool(GEMINI_API_KEY)
			}
		except Exception as e:
			return {"status": "error", "error": str(e)[:300]}
			
	return app

app = create_app()
