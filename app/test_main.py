from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

def test_health_check():
    """اختبار نقطة النهاية /health"""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "service": "secure-ci-cd-api"}

def test_predict_endpoint():
    """اختبار نقطة النهاية /predict"""
    response = client.post(
        "/predict",
        json={"log_message": "test log"}
    )
    assert response.status_code == 200
    assert "is_anomaly" in response.json()
