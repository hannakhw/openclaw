from news_curator.x_fast_pipeline import xfast_save_draft

post_text = """[NEWS] 토요타, 텍사스 159MW 태양광 발전소와 장기 전력구매계약 체결

- 토요타 모터 북미(Toyota Motor North America)가 텍사스주 러넬스 카운티의 노턴 솔라 프로젝트(Norton Solar Project)와 장기 가상 전력구매계약(VPPA)을 체결했다.

- 이 태양광 발전소의 용량은 159MWdc로, 2025년 10월 상업 운전을 시작했다. 개발사 아반투스(Avantus)가 소유하고 토요타 쓰쇼 아메리카(Toyota Tsusho America)가 에너지 중개를 맡는 구조다.

- 건설 피크 시점에 약 250개의 일자리를 창출했으며, 지역 경제에 지속적인 기여가 예상된다.

- 아반투스는 캘리포니아와 미국 남서부에서 약 24GW의 태양광 용량과 75GWh의 에너지 저장 설비를 운영하는 대규모 신재생에너지 기업이다.

- 글로벌 자동차 제조사들이 공장 전력을 신재생에너지로 전환하는 흐름이 가속화되고 있으며, 토요타의 이번 계약도 탄소중립 목표의 일환이다."""

xfast_save_draft('8b8a440eee0b', post_text)
print('Draft saved')
