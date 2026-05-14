FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY flask_ml/requirements.txt .
RUN pip install --no-cache-dir --default-timeout=100 -r requirements.txt

# Copy application
COPY flask_ml/app.py .

# Copy organized models
COPY flask_ml/models/qualite/   ./models/qualite/
COPY flask_ml/models/finance/   ./models/finance/
COPY flask_ml/models/produit/   ./models/produit/
COPY flask_ml/models/marketing/ ./models/marketing/

# Copy data files
COPY flask_ml/data/ ./data/

# Create logs directory
RUN mkdir -p /app/logs

EXPOSE 5000

CMD ["python", "-u", "app.py"]
