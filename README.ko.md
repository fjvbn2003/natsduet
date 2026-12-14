# natsduet

[English](README.md) · [CI](https://github.com/fjvbn2003/natsduet/actions/workflows/ci.yml) · [두 VM 실험](tests/two-guest.json) · [기여 가이드](CONTRIBUTING.ko.md) · [브랜치 전략](BRANCHING.md) · [보안 신고](SECURITY.md)

**JetStream 메시지 전체를 대조하고 빠진 뒷부분만 순서대로 재생합니다.**

100개 중 82개에서 복사가 끊겼을 때, 남은 18개만 발행해도 되는지
확인하는 도구입니다. 두 서버에서 첫 번째 메시지부터 비교합니다.
37번째 메시지 하나만 달라도 전체 작업을 중단합니다.

[bin/natsduet](bin/natsduet)은 Linux와 macOS용 Python 3.9 이상 단일 파일입니다.
표준 라이브러리로 [NATS 프로토콜](https://docs.nats.io/reference/protocols/client)과
JetStream API를 사용합니다. 상주 프로세스와 자동 승격 기능은 없습니다.

## 직접 시험하기

```sh
make lint test
make integration
```

첫 줄은 로컬 모의 서버로 동작합니다. 둘째 줄은 Docker 또는
`RUNTIME=podman`으로 버전을 고정한 JetStream 서버 두 대를 루프백에 띄웁니다.
일부만 재생된 상태, 빈 메시지, 바이너리, 반복 헤더, 승인 이후 변경,
경합, 순서 불일치, 중간 삭제를 시험합니다.
[NATS 2.15.3을 두 호스트에서 실행한 기록](tests/two-guest.json)도 확인할 수 있습니다.

## 검토 후 재생하기

1. A의 발행을 멈추고 B를 격리합니다. 독립 서버 두 대에 각각 복제본 1개,
   파일 저장, limits 보존 정책과 같은 범위의 subject를 갖는 스트림을
   미리 만듭니다. B의 다른 발행자, 소비자, 일반 구독자, 요청 처리기,
   subject 매핑과 외부 전달 경로를 모두 차단하세요. **재생하면 원래
   subject로 실제 발행됩니다.** 구독자가 연결돼 있으면 결제나 알림이
   반복될 수 있습니다.
2. 환경 변수에 `NATSDUET_A_TOKEN` 또는 `NATSDUET_A_USER`와
   `NATSDUET_A_PASSWORD`를 설정합니다. B에는 `NATSDUET_B_` 접두사를 씁니다.
   두 쪽 모두 `$JS.API.STREAM.INFO.<stream>`,
   `$JS.API.STREAM.MSG.GET.<stream>` 요청과 `_INBOX.*` 응답 수신이 필요합니다.
   대상 subject 발행 권한은 적용할 때 B에만 부여합니다.
3. 계획을 출력하고 두 주소와 SHA-256, 발행할 순서 범위를 검토합니다.

```sh
a=tls://source.example.org:4222/ORDERS
b=tls://standby.example.org:4222/ORDERS
bin/natsduet plan "$a" "$b" --json
```

검토한 승인 해시 전체를 `REVIEWED_PLAN`에 넣습니다. 양쪽 데이터, 서버 식별자,
스트림 생성 시각, 설정이 달라지면 기존 승인은 만료됩니다. 쓰기 자격 증명은
별도로 보호합니다. `--isolated`는 운영자가 위 격리 조치를 확인했다는 뜻입니다.
도구가 일반 구독자, 외부 전달 경로, 매핑을 모두 찾아낼 수는 없습니다.

```sh
bin/natsduet apply "$a" "$b" --isolated --approve "$REVIEWED_PLAN"
bin/natsduet verify "$a" "$b"
bin/natsduet check "$a" "$b" --prometheus
```

메시지마다 대상 스트림과 직전 순서 번호를 조건으로 지정하고 서버 응답과
실제 저장 결과를 대조합니다. 도중에 연결이 끊기면 일부만 저장됐을 수 있습니다.
양쪽을 살펴보고 새 계획을 검토하세요. 자동 재시도, 삭제, 트래픽 자동 전환은 없습니다.

## 검증 범위

| 관찰 결과 | 처리 |
| --- | --- |
| B의 1번째부터 N번째까지 모두 일치 | A의 나머지만 제안 |
| B가 앞서거나 내용이 다름, 소비자가 있음, 보존 한도로 기존 메시지를 잃을 수 있음 | 작업 중단 |
| 중간 삭제, 초기화, 시작 번호 변경, 미러 또는 변환 설정 | 재생 거부 |
| 모두 일치 | 쓰기 생략 |

- 순서, subject, 본문, 애플리케이션 헤더의 값과 순서를 비교합니다.
  고유한 `Nats-Msg-Id`는 보존하고 두 발행 조건 헤더는 새로 만듭니다.
  그 밖의 예약된 `Nats-*` 헤더와 중복 ID는 거부합니다. 서버 시각, 소비자
  진행 위치, 설정, 접근 정책은 복사하지 않습니다.
- 첫 토큰이 고정된 단순 ASCII subject와 기본 도메인의 독립 계정을 사용합니다.
  두 서버를 연결하는 경로를 없애세요. 별도 백업을 유지하고 데이터의 업무 규칙을
  확인한 뒤 운영자가 직접 전환을 결정합니다. 동시 쓰기 중의 시점 일관성과
  구독자의 정확히 한 번 처리는 보장하지 않습니다.
- 기본값은 각 스트림 1,000건, 본문과 헤더 합계 16 MiB, 명령당 300초입니다.
  전체를 메모리에 읽습니다. `--max-messages`, `--max-bytes`, `--timeout`으로
  조정하고 B의 추가 헤더 용량도 확보합니다. 대규모 스트림이나 잘린 이력에는
  전용 백업 도구를 사용하세요.
- 별도 신뢰 루트는 `--ca-file`, 두 서버 모두 INFO 전 TLS를 사용하면
  `--tls-first`를 지정합니다. 루프백 밖의 `nats://`는 격리 시험에 한해
  `--allow-plaintext`로 허용합니다.
- `check --json`과 `check --prometheus`는 subject와 본문, 자격 증명을 제외한
  집계값을 출력합니다. 종료 코드 0은 성공, 1은 차이 또는 실행 오류, 2는 입력 오류입니다.
