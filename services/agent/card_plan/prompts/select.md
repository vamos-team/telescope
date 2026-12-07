# 단계: 카드 고르기

입력:
- `prompt`: 담당자가 쓴 문장
- `candidates`: 캔버스에 올릴 수 있는 카드 후보. `id`, `kind`(`table` 공시 표, `dash` 시각화, `doc` 공용 문서), `title`, `snippet`, `published_date`
- `news`: 참고용 뉴스 기사. 카드로 고를 수 없다

출력(JSON):
- `picks`: 고른 후보 목록. 관련이 높은 순서. 항목마다
  - `id`: `candidates`에 있는 ID 그대로
  - `reason`: 이 카드가 문장과 왜 관련 있는지 한 문장, 100자 이하

규칙:
- `candidates`의 ID만 고른다. `news`의 ID는 고르지 않는다. 뉴스 내용은 `reason`에서 언급만 할 수 있다.
- 문장과 관련 없는 후보는 고르지 않는다. 관련 있는 후보가 없으면 빈 목록을 낸다.
- `reason`에 입력에 없는 숫자를 쓰지 않는다.
