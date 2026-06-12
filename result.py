import requests

from config import STUDENT_ID, TEACHER_BASE_URL


def main() -> None:
    resp = requests.get(
        f"{TEACHER_BASE_URL}/competition/result",
        headers={"X-Student-ID": STUDENT_ID},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    print(data)
    # ResultResponse: student_id, score, status, current_question
    print(
        f"student_id={data.get('student_id')} | "
        f"score={data.get('score')} | "
        f"status={data.get('status')} | "
        f"current_question={data.get('current_question')}"
    )


if __name__ == "__main__":
    main()
