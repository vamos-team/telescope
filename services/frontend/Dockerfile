FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
# 배포 이미지는 서버 연결 모드로 빌드한다(VITE_ 값은 빌드할 때 코드에 박혀 실행 중에는 바꿀 수 없음).
# 데모 이미지가 필요하면 --build-arg VITE_CANVAS_SYNC=local. API 주소(VITE_API_BASE)는 비워 같은 출처(Ingress /api)로 부른다
ARG VITE_CANVAS_SYNC=server
ENV VITE_CANVAS_SYNC=$VITE_CANVAS_SYNC
# 공시 검색·표·대시보드도 서버(research API)에서 받는다. 예시 데이터로 되돌리려면 --build-arg VITE_FILING_SYNC=local
ARG VITE_FILING_SYNC=server
ENV VITE_FILING_SYNC=$VITE_FILING_SYNC
# 분석·질문 생성도 서버(research 분석 API)로 보낸다. 브라우저 목업으로 되돌리려면 --build-arg VITE_ANALYSIS_SYNC=local
ARG VITE_ANALYSIS_SYNC=server
ENV VITE_ANALYSIS_SYNC=$VITE_ANALYSIS_SYNC
# 예측 평가 실행도 서버(research 평가 API #289)로 보낸다. ANALYSIS가 server일 때만 켜진다.
# 데모 반영으로 되돌리려면 --build-arg VITE_EVALUATION_SYNC=local
ARG VITE_EVALUATION_SYNC=server
ENV VITE_EVALUATION_SYNC=$VITE_EVALUATION_SYNC
# 캔버스 AI 프롬프트 카드 배치(#527·#528)도 서버(research 카드 구성 API, ai #526)로 보낸다.
# 끄려면 --build-arg VITE_PROMPT_SYNC=local(서버 캔버스에서는 입력창이 꺼지고 목업 저장은 막힌다)
ARG VITE_PROMPT_SYNC=server
ENV VITE_PROMPT_SYNC=$VITE_PROMPT_SYNC
# 캔버스 AI 요약(#628)도 서버(research 요약 API #630, 요약 Agent #627)로 보낸다.
# 끄려면 --build-arg VITE_SUMMARY_SYNC=local(서버 캔버스에서 하단 중앙바 [요약] 버튼은 보이지만 비활성이고 툴팁으로 "준비 중"이라고 알린다)
ARG VITE_SUMMARY_SYNC=server
ENV VITE_SUMMARY_SYNC=$VITE_SUMMARY_SYNC
# 캔버스 애널리스트 Agent 카드(#658)도 서버(research 애널리스트 Agent API #657, 애널리스트 Agent #659)로 보낸다.
# 끄려면 --build-arg VITE_ANALYST_VIEW_SYNC=local([애널리스트] 버튼은 보이지만 비활성이고 툴팁으로 "준비 중"이라고 알린다)
ARG VITE_ANALYST_VIEW_SYNC=server
ENV VITE_ANALYST_VIEW_SYNC=$VITE_ANALYST_VIEW_SYNC
# 캔버스 헤더 [생성하기] 보고서(#832)도 서버(research 보고서 API #836, 보고서 Agent #842)로 보낸다.
# 끄려면 --build-arg VITE_REPORT_SYNC=local(묶음마다 고정 예시 보고서를 보인다)
ARG VITE_REPORT_SYNC=server
ENV VITE_REPORT_SYNC=$VITE_REPORT_SYNC
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
