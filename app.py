from flask import Flask
import random
import time
import logging

app = Flask(__name__)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@app.route("/")
def index():
    delay = random.uniform(0, 0.5)
    time.sleep(delay)

    if random.random() < 0.1:
        logger.error("request simulated error")
        return "Erreur simulée", 500

    logger.info("request simulated success")
    return "OK", 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)