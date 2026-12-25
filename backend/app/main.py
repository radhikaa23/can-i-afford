from fastapi import FastAPI

app = FastAPI()

@app.get("/")
def home():
    return {
        "message": "Can I Afford API is running!"
    }