# What needs you

1. **Score an AI model.** This is the one gap that matters. It needs your key and should cost well under $1.
   1. Copy `.env.example` to `.env`. Set `LLM_MODEL=google_genai:gemini-3.1-flash-lite` and `GOOGLE_API_KEY`. Never paste the key into a chat.
   2. Start the app, score the model on all 88 cases and record the five replays. The caps are raised for the evaluation only:
      ```bash
      docker compose up --build --wait
      docker compose run --rm --user root -e DAILY_CAP_USD=5 -v ./api/parcelmend/evals/results:/app/parcelmend/evals/results api python -m parcelmend.evals.runner --split all --save
      docker compose run --rm --user root -e DAILY_CAP_USD=5 -v ./api/parcelmend/replays:/app/parcelmend/replays api python -m parcelmend.replay
      docker compose up --build
      ```
   3. The Results page now shows the model's scores next to the baseline. Copy the numbers into README.md and UPWORK.md, whatever they are.
   4. Do not tune against the blind cases. Improve on the development set only, and log each round in EVALS.md.
2. **First build with the official images.** Docker Hub was blocked where this was built, so the Docker setup was tested on equivalent local base images. Run `docker compose up --build` once and check that all three services turn healthy.
3. **Put it online.** Follow DEPLOY.md, then add the address to README.md and UPWORK.md.
4. **Record the 90-second video.** The script is in UPWORK.md. Record it after the AI model is connected.
5. **Know that the commits are signed "Claude".** The history shows honestly how this was built. Your own commits will carry your name.
6. **Read INTERVIEW.md** until you can explain each answer without it.
7. **Decide on the name.** Search a trademark register before you use Parcelmend for anything beyond a portfolio.
