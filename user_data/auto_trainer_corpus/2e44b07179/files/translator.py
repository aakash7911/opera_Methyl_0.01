import json
import os
import urllib.request

def translate_and_compare(text: str) -> dict:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("環境変数 OPENAI_API_KEY を設定してください。")

    prompt = (
        "次の日本語の文を自然な英語とスペイン語に翻訳し、"
        "それぞれのニュアンスや丁寧さの違いを日本語で簡潔に解説してください。"
        "必ずJSON形式で次のキーを含めてください: "
        '{"english": "...", "spanish": "...", "nuance_comparison": "..."}\n\n'
        f"対象テキスト: {text}"
    )

    payload = {
        "model": "gpt-4o-mini",
        "messages": [
            {"role": "system", "role": "You are a helpful multilingual translation assistant."},
            {"role": "user", "content": prompt},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.3,
    }

    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.loads(resp.read().decode("utf-8"))

    content = result["choices"][0]["message"]["content"]
    return json.loads(content)

if __name__ == "__main__":
    sample_text = "明日の会議は少し遅れるかもしれませんが、必ず参加します。"
    output = translate_and_compare(sample_text)

    print("英語訳:", output.get("english", ""))
    print("スペイン語訳:", output.get("spanish", ""))
    print("\nニュアンスの比較:")
    print(output.get("nuance_comparison", ""))
