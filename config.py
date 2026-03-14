import os
from dotenv import load_dotenv

load_dotenv()

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")

# Models
MODEL_MAIN   = os.getenv("MODEL_MAIN", "qwen2.5:0.5b")
MODEL_SAFETY = os.getenv("MODEL_SAFETY", "qwen2.5:0.5b")

# Risk threshold: local small models can over-score, so default is slightly higher.
RISK_THRESHOLD = float(os.getenv("RISK_THRESHOLD", "0.85"))

# Max allowed response length (characters)
MAX_RESPONSE_LENGTH = 3000

# Rate limiting: max requests per minute
RATE_LIMIT = 30
