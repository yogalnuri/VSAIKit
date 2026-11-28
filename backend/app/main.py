from fastapi import FastAPI

app = FastAPI(title="AI Delivery Control Plane")


@app.get("/")
def root() -> dict[str, str]:
    return {"status": "ok"}
