# المرحلة 1: البناء (Builder)
FROM python:3.12-slim AS builder

WORKDIR /app

# تثبيت الاعتمادات في بيئة افتراضية (Virtual Environment)
COPY requirements.txt .
RUN python -m venv /opt/venv && \
    /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

# المرحلة 2: التشغيل (Runtime)
FROM python:3.12-slim AS runtime

# إنشاء مستخدم غير root لتشغيل التطبيق (ممارسة أمنية هامة)
RUN useradd -m -u 1000 appuser

WORKDIR /app

# نسخ البيئة الافتراضية من مرحلة البناء
COPY --from=builder /opt/venv /opt/venv

# نسخ كود التطبيق
COPY . .

# تعيين متغيرات البيئة لاستخدام الـ venv
ENV PATH="/opt/venv/bin:$PATH"
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# تغيير ملكية الملفات للمستخدم الجديد والتبديل إليه
USER appuser

# فتح المنفذ 8000
EXPOSE 8000

# أمر التشغيل
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
