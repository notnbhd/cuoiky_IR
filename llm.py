from openai import OpenAI

from config import LLM_PROXY_URL, LLM_MODEL, STUDENT_ID

client = OpenAI(base_url=LLM_PROXY_URL, api_key=STUDENT_ID)

SYSTEM_PROMPT = (
    "You are a multiple-choice answering assistant. "
    "Given context and a question with options A/B/C/D, respond with ONLY a "
    "single uppercase letter: A, B, C, or D. "
    "Do NOT include any explanation, punctuation, or extra text."
)


def _extract_answer(text: str) -> str:
    if not text:
        return "A"
    for ch in text.strip().upper():
        if ch in "ABCD":
            return ch
    return "A"


def answer_mcq(question: str, context_chunks: list[str], retries: int = 2) -> str:
    context = "\n\n".join(context_chunks)
    if context:
        user_msg = f"Context:\n{context}\n\nQuestion:\n{question}"
    else:
        user_msg = f"Question:\n{question}"

    # Never let a transient LLM/network error 500 the /ask endpoint and lose the
    # question — retry a couple of times, then fall back to "A" so we always
    # return a valid single-letter answer.
    for attempt in range(retries + 1):
        try:
            res = client.chat.completions.create(
                model=LLM_MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_msg},
                ],
                max_tokens=5,
                temperature=0,
            )
            raw = res.choices[0].message.content or ""
            return _extract_answer(raw)
        except Exception as exc:
            print(f"[llm] answer_mcq attempt {attempt + 1}/{retries + 1} failed: {exc}")

    print("[llm] All LLM attempts failed — falling back to 'A'.")
    return "A"
