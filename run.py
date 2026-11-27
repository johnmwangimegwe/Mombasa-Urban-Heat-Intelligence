"""Start the application locally with python run.py."""
import uvicorn
if __name__=='__main__':
    print('Mombasa Urban Heat Intelligence\nOpen http://127.0.0.1:8080\nPress Ctrl+C to stop.',flush=True)
    uvicorn.run('app.main:app',host='127.0.0.1',port=8080,reload=False)
