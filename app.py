from fastapi import FastAPI, Request, File, UploadFile
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
import os
import tempfile
from session_processor import SessionsProcessor

app = FastAPI(title="Пинг СпамБота")

templates = Jinja2Templates(directory="templates")



@app.get("/", response_class=HTMLResponse)
async def main_page(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/upload")
async def upload_sessions(
    request: Request,
    archive_file: UploadFile = File(...)
):

    try:
        processor = SessionsProcessor(max_concurrent=2)
        
        temp_archive = tempfile.NamedTemporaryFile(delete=False, suffix=archive_file.filename)
        
        try:
            content = await archive_file.read()
            temp_archive.write(content)
            temp_archive.close()
            
            results = await processor.process_archive(temp_archive.name)
            
            
        finally:
            os.unlink(temp_archive.name)
        
        return templates.TemplateResponse("result.html", {
            "request": request,
            "results": results,
            "message": "Проверка через СпамБот завершена!",
            "success": True
        })
        
    except Exception as e:
        return templates.TemplateResponse("result.html", {
            "request": request,
            "uploaded_files": [],
            "message": f"Ошибка проверки: {str(e)}",
            "error": True
        })


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
