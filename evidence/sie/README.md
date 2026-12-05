# SIE rerank capture

The four case reports were sent to `POST /v1/rerank` on an official Superlinked SIE 0.11.6 process bound to loopback and running on Apple Silicon CPU. SIE reported `X-SIE-Served-By: local` and advertised the model revision `c5ee24cb16019beea0893ab7796b1df96625c6b8`. The capture preserves the request, candidate order, raw response, and HTTP round-trip time for each case. [SIE release](https://pypi.org/project/sie-server/0.11.6/) · [Model checkpoint](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2/tree/c5ee24cb16019beea0893ab7796b1df96625c6b8)

| Case | First playbook | Raw SIE score |
| --- | --- | ---: |
| Checkout | Heading | 7.885292 |
| Pagination | Current page | 8.014771 |
| Navigation | Disabled state | 7.879614 |
| Toolbar | Identify the intended actions | 6.119587 |

The relevance scores are model outputs on a raw scale. Landmark uses their order and checks the source and browser evidence separately before proposing any change.

## Reproduce

Use Python 3.12. Installing SIE and loading the public model require network access the first time.

```sh
python3.12 -m venv .venv-sie
.venv-sie/bin/python -m pip install -r requirements-sie.txt
bash scripts/run-sie.sh
```

In another terminal, check readiness and refresh the capture.

```sh
curl --fail http://127.0.0.1:8080/readyz
python3.12 -m scripts.record_sie --url http://127.0.0.1:8080
```

Set `LANDMARK_SIE_URL=http://127.0.0.1:8080` on the Landmark process to enable live scoring. The default setting replays scores only for identical query text, model, and ordered candidates. The tests verify that edits to any matching input and invalid SIE responses cause the app to abstain.

```sh
python3.12 -m unittest discover -s tests -p test_ranking.py -v
```
