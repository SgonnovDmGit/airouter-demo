"""List an AIRouter catalog or send a synchronous chat request."""

import argparse
import json
import os
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("catalog", "chat"))
    parser.add_argument("--vendor")
    parser.add_argument("--model")
    parser.add_argument("--prompt", default="Say hello in one sentence.")
    args = parser.parse_args()
    base = os.environ.get("AIROUTER_BASE_URL", "http://localhost:8080/v1").rstrip("/")
    key = os.environ.get("AIROUTER_CONSUMER_KEY")
    if not key:
        parser.error("Set AIROUTER_CONSUMER_KEY")
    if args.action == "catalog":
        request = Request(base + "/models", headers={"Authorization": f"Bearer {key}"})
        with urlopen(request, timeout=30) as result:
            print(json.dumps(json.load(result)["models"], indent=2, ensure_ascii=False))
        return
    if not args.vendor or not args.model:
        parser.error("For chat, pass --vendor and --model from the catalog")

    from openai import OpenAI

    with OpenAI(base_url=base, api_key=key, timeout=90, max_retries=0) as client:
        answer = client.chat.completions.create(
            model=args.model,
            messages=[{"role": "user", "content": args.prompt}],
            extra_body={"vendor": args.vendor},
        )
        print(answer.choices[0].message.content)


if __name__ == "__main__":
    main()
