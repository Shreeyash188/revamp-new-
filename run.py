import os
import uvicorn

if __name__ == "__main__":
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    
    uvicorn.run(
        "main:app",
        host="127.0.0.1",
        port=8000,
        access_log=False,  # The application logs each request to stdout and app.log.
        reload=True,
        reload_dirs=[os.path.join(BASE_DIR, "backend")],
        reload_excludes=[".repo_cache/*", ".repo_cache\\*"],  # 👈 relative pattern, both slash styles for Windows safety
    )
