from news_curator.x_fast_pipeline import xfast_save_draft

post_text = """[NEWS] 젠슨 황 "2027년까지 엔비디아 AI 하드웨어 1조 달러 판매 전망"

- 엔비디아(NVIDIA) CEO 젠슨 황이 GTC 2026 키노트에서 블랙웰(Blackwell)과 차세대 베라 루빈(Vera Rubin) 칩의 수주 규모가 2027년까지 1조 달러(약 1,450조 원)에 달할 것이라고 밝혔다.

- 이는 불과 수개월 전 제시한 5,000억 달러 전망의 두 배 수준이다. 황 CEO는 "2027년까지 최소 1조 달러를 본다. 사실 공급이 부족할 것이며, 컴퓨팅 수요는 그보다 훨씬 클 것"이라고 강조했다.

- 수요 폭발의 핵심 동력은 에이전틱 AI(Agentic AI)다. 단순 모델 훈련을 넘어 AI 에이전트가 실시간으로 추론(inference)하는 시대가 본격화되면서 GPU 수요가 급증하고 있다.

- GTC 2026에서는 베라 루빈 GPU 플랫폼, DLSS 5, 로보틱스 파트너십 등도 함께 발표됐다. 엔비디아는 AI 칩뿐 아니라 네트워킹, 소프트웨어까지 '풀스택 AI' 전략을 가속화하고 있다.

- 삼성, SK하이닉스 등 한국 반도체 기업에도 직접적 수혜가 예상된다. 마이크론은 이미 엔비디아 베라 루빈용 HBM4 양산에 돌입했다."""

xfast_save_draft('7c9e26a4dc68', post_text)
print('Draft saved')
