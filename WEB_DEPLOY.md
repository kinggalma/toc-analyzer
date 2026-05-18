# 목차 분석 프로그램 웹 배포

이 폴더는 Render 같은 Python 웹 서비스에 바로 배포할 수 있는 Streamlit 앱입니다.

## 필수 포함 파일

- `app.py`
- `requirements.txt`
- `Procfile`
- `render.yaml`
- `.streamlit/config.toml`
- `data/toc_data.xlsx`

원본 PDF 파일은 앱 실행에는 필요하지 않습니다. PDF를 다시 분석해서 데이터를 갱신할 때만 로컬에서 사용합니다.
PDF를 다시 분석해야 할 때는 로컬 PC에서 `pip install -r requirements-extract.txt`를 사용합니다.

## Render 배포 순서

1. 이 폴더를 GitHub 저장소로 올립니다.
2. Render에서 `New` -> `Web Service`를 선택합니다.
3. GitHub 저장소를 연결합니다.
4. `render.yaml` 또는 `Procfile` 설정으로 배포합니다.
5. 배포가 끝나면 Render가 제공하는 `https://...onrender.com` 주소로 접속합니다.

휴대폰에서도 같은 주소로 접속하면 PC가 꺼져 있어도 사용할 수 있습니다.
