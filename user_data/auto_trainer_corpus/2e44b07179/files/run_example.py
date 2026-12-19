from translator import translate_and_compare

def main() -> None:
    phrases = [
        "お忙しいところ恐縮ですが、ご確認いただけますでしょうか。",
        "今日は天気がいいので、少し散歩してから帰ろうと思います。",
    ]

    for item in phrases:
        print("-" * 50)
        print("元の日本語:", item)
        try:
            data = translate_and_compare(item)
            print("EN:", data["english"])
            print("ES:", data["spanish"])
            print("解説:", data["nuance_comparison"])
        except Exception as exc:
            print("実行エラー:", exc)

if __name__ == "__main__":
    main()
