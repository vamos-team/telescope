# 장애 대응 런북

Slack으로 알림이 오면 아래에서 알림 이름을 찾는다. 모든 명령은 `kubectl -n p3-1` 기준이다.
알림 규칙은 `infra/k8s/prometheus.yaml`, 전송 설정은 `infra/k8s/alertmanager.yaml`에 있다.

## 훈련으로 확인한 것

서비스를 0개로 줄여 장애를 내고 알림이 오기까지와 복구 시간을 쟀다. 시간은 장애를 낸 시점부터다.

| 장애 | 알림 | Alertmanager 수신 | Slack 도착 | 복구(0개 → 준비 완료) | 요청 |
|---|---|---|---|---|---|
| model-server 중단 | `ServiceDown` | 71초 | 102초 | 13초 | 장애 내내 실패 |
| retrieval 중단 | `ServiceMissing` | 127초 | 157초 | 9초 | 장애 내내 실패 |
| Kafka 중단 | `KafkaDisconnected` | 173초 | 203초 | 26초 | 캔버스는 계속 응답, 서버 간 전달만 실패 |

- 알림 시간은 규칙의 `for`(1~2분)에 Prometheus 수집 주기(15초)와 Alertmanager 대기(30초)가 더해진 값이다.
- 복구 시간은 개수를 되돌린 뒤 파드가 준비되기까지다. 파드가 죽었다가 저절로 다시 뜨는 경우는 훈련하지 않았다.
- 처음 훈련에서 Kafka 중단은 알림이 오지 않았다. 캔버스의 Kafka 연결 수를 보는 `KafkaDisconnected`를 추가했다. 규칙을 추가하기 전에는 8분 동안 알림이 없었다.
- 서비스 중단 알림은 3분 대기에서 1분으로 줄였다. 줄이기 전에는 model-server 193초, retrieval 253초였다.
- retrieval이 멈추면 research가 오류를 내므로 `HighErrorRate`(research)가 함께 올 수 있다. 원인은 retrieval이다.

## 알림별 대응

공통으로 먼저 본다.

```bash
kubectl -n p3-1 get pods
kubectl -n p3-1 get events --sort-by=.lastTimestamp | tail -20
kubectl -n p3-1 logs deploy/<서비스> --tail=100
```

### ServiceDown / ServiceMissing (서비스가 보이지 않음)

1. `get pods`에서 해당 파드가 없는지, `Pending` · `CrashLoopBackOff`인지 본다.
2. 파드가 없으면 개수를 확인하고 되돌린다. HPA가 있는 retrieval은 최소 2개다.
   ```bash
   kubectl -n p3-1 get deploy <서비스>
   kubectl -n p3-1 scale deploy/<서비스> --replicas=<원래 개수>
   ```
3. 파드가 `Pending`이고 이벤트에 `exceeded quota`가 있으면 팀 CPU 한도(`limits.cpu` 16개)가 찬 것이다. 쓰지 않는 파드를 줄이거나 임시 파드를 지운다.
   ```bash
   kubectl -n p3-1 describe resourcequota
   ```
4. `CrashLoopBackOff`면 `logs --previous`로 직전 종료 원인을 본다.

### KafkaDisconnected (캔버스가 Kafka와 연결이 없음)

캔버스 서버가 둘 이상일 때 서버 사이의 커서·접속 정보 전달이 멈춘다. 같은 서버에 붙은 사용자끼리는 계속 동작하고, 캔버스 자체는 정상 응답한다.

1. Kafka가 떠 있는지 본다: `kubectl -n p3-1 get sts kafka`
2. 0개면 되돌린다: `kubectl -n p3-1 scale sts/kafka --replicas=1`. 데이터는 볼륨에 남아 있다.
3. 떠 있는데 연결이 없으면 `kubectl -n p3-1 logs sts/kafka --tail=100`을 본다.
4. 복구되면 캔버스는 재시작 없이 저절로 다시 연결된다(훈련에서 확인).

### HighErrorRate (5xx 비율 증가)

알림의 서비스 이름이 호출하는 쪽일 수 있다. 같은 시각에 `ServiceDown`·`ServiceMissing`이 있으면 그 서비스부터 본다. 없으면 해당 서비스 로그의 오류를 본다. Grafana의 요청 추적(Tempo)에서 실패한 요청의 어느 구간이 오류인지 볼 수 있다.

### HighLatency / KafkaConsumerLag / JobQueueBacklog

느려지거나 밀린 경우다. 해당 서비스의 CPU·메모리가 한도에 닿았는지(`kubectl -n p3-1 top pods`), 연결된 서비스(model-server, retrieval, DB)가 느린지 순서로 본다.

## 백업에서 복원

정기 백업은 매일 02:00에 S3 `backups/rds/`, `backups/chroma/`에 올라간다(최근 7개). 복원 연습 결과는 PR #654에 있다. DB는 `pg_restore`로, Chroma는 tar를 빈 데이터 폴더에 풀고 같은 버전의 Chroma를 띄워 되살렸다.
