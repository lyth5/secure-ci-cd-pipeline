from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="AI-Powered Secure CI/CD Pipeline API")

class LogEntry(BaseModel):
    log_message: str

@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "secure-ci-cd-api"}

@app.post("/predict")
def predict_anomaly(entry: LogEntry):
    # قيمة وهمية حالياً
    prediction = 0 
    
    return {
        "input": entry.log_message,
        "is_anomaly": prediction,
        "score": 0.05,
        "note": "This is a placeholder. Model integration comes in Month 3."
    }
