from fastapi import FastAPI

app = FastAPI(title="SSK Gym")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
