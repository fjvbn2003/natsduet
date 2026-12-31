# natsduet

[English](README.md) · [그림으로 보기](#지연이-0인-미러-두-개의-차이) · [로컬 실습](#메시지-세-건-중-빠진-부분만-재생하기) · [실패·복구 데모](https://fjvbn2003.github.io/duet-lab/tools.html?tool=natsduet&lang=ko) · [Wiki](https://github.com/fjvbn2003/natsduet/wiki) · [기여 가이드](CONTRIBUTING.ko.md) · [보안 제보](SECURITY.md) · [CI](https://github.com/fjvbn2003/natsduet/actions/workflows/ci.yml)

**JetStream 메시지 전체를 대조하고 빠진 뒷부분만 순서대로 재생합니다.**

100개 중 82개에서 복사가 끊겼을 때, 남은 18개만 발행해도 되는지
확인하는 도구입니다. 두 서버에서 첫 번째 메시지부터 비교합니다.
37번째 메시지 하나만 달라도 전체 작업을 중단합니다.

[bin/natsduet](bin/natsduet)은 Linux와 macOS용 Python 3.9 이상 단일 파일입니다.
표준 라이브러리로 [NATS 프로토콜](https://docs.nats.io/reference/protocols/client)과
JetStream API를 사용합니다. 상주 프로세스와 자동 승격 기능은 없습니다.

## 메시지 세 건 중 빠진 부분만 재생하기

이 저장소의 `main`에서 **Code → Download ZIP**을 선택하세요. 압축을 풀고 `natsduet-main` 폴더에서 실행합니다. 이미 복제했다면 같은 브랜치의 최상위 폴더를 사용하세요.

로컬 JetStream 모의 서버 두 대와 실제 클라이언트를 사용합니다. 두 번째 실험은 새 서버 쌍에서 시작합니다. 컨테이너나 실제 계정은 필요 없습니다.

```sh
python3 -B tests/demo.py --lang ko
```

예상 출력

```text
로컬 JetStream 모의 서버에서 두 상황을 따로 시험했습니다.
첫 메시지가 다릅니다. 계획 거부, 발행 0건.
첫 메시지가 같습니다. 추가 발행 2건, 검증 3건.
다시 계획을 세우니 남은 메시지가 0건입니다.
```

첫 메시지가 다르면 발행을 멈추고 양쪽 기록을 보존하세요. 두 번째 실험에서만 앞부분이 일치합니다.

[실험 결과와 다른 방식 비교](https://fjvbn2003.github.io/duet-lab/cases/ko/natsduet.html) · [두 VM 실험](tests/two-guest.json)

### 지연이 0인 미러 두 개의 차이

[![원본 순번은 1, 3, 5, 6입니다. 지연이 0인 기존 미러에는 2번도 남아 있습니다.](docs/recovery.ko.svg)](https://fjvbn2003.github.io/duet-lab/flow.html?tool=natsduet&lang=ko&step=1)

로컬 실습에서는 메시지 세 건이 순서대로 이어집니다. 아래 실험에서는 미러가 멈춘 사이에 A에서 2번과 4번을 지웠습니다. 기존 미러에는 2번이 남았고 새 미러에는 없었습니다. 소비자를 다시 시작하기 전에 양쪽 순번과 본문을 대조하세요.

[직접 조작하기](https://fjvbn2003.github.io/duet-lab/flow.html?tool=natsduet&lang=ko&step=1) · [짧은 GIF 보기](https://fjvbn2003.github.io/duet-lab/animations/natsduet.ko.gif) · [복구 전 확인 순서](https://github.com/fjvbn2003/duet-lab/wiki/Recovery-decisions-KO)

## 상시 미러와 검토 후 재생 중 무엇을 쓸까요?

원본을 따라가는 읽기 전용 스트림에는
[JetStream 미러](https://docs.nats.io/nats-concepts/jetstream/source_and_mirror)가
적합합니다. 기존 메시지를 모두 비교하고 승인한 구간만 독립 스트림에 추가하려면
natsduet을 검토하세요. B에 메시지가 남아 있어도 A의 순번이 끊기면 거절합니다.

NATS 2.15.3에서 A의 ORDERS에 로컬 미러를 붙이고 B에는 독립된 ORDERS를
만들었습니다. 같은 메시지의 순번과 주제, 본문을 직접 읽었습니다.

| 단계 | A의 로컬 미러 | B의 독립 스트림 |
| --- | --- | --- |
| 1, 2 발행, 승인 전 | 1, 2 | 비어 있음 |
| 1, 2 승인 후 3 발행 | 1, 2, 3 | 1, 2 |
| 3 승인 | 1, 2, 3 | 1, 2, 3 |
| 원본의 2 삭제 후 4 발행 | 1, 2, 3, 4 | 1, 2, 3 유지, `source_invalid` |

미러는 삭제 전에 2를 받은 상태였습니다. 삭제 후 새로 만든 미러나 도메인 간
통신 장애, 소비자 상태는 이 비교의 범위 밖입니다. 별도 시험 호스트에서
`make compare`로 재현할 수 있습니다. [시험 코드](tests/compare_mirror.py) · [실측 자료](tests/mirror.json).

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
   미리 만듭니다. B의 스트림은 발행 응답을 보내야 하므로 `no_ack`를 켜지
   마세요. B의 다른 발행자, 소비자, 일반 구독자, 요청 처리기,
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

## 원본 없이 B 검사하기

스트림을 삭제하고 같은 이름으로 다시 만들 수 있습니다. 양쪽에서 같은 이벤트가
사라져도 두 스트림이 일치할 수 있습니다. 0.2부터 차단되지 않은 계획에는
`standby_sha256`이 표시됩니다. B 주소, 순서 범위, 업무 마감 기록, 시각과 함께
별도로 보호되는 곳에 보관하고 이전 기준도 유지하세요. `approval`은 특정 재생을
승인하는 값이고 `standby_sha256`은 재생 완료 후 B의 예상 상태를 나타냅니다.
0.1에서 만든 계획은 새로 검토하세요.

복사 직후와 장애 복구 시에 아래 검사를 실행합니다. B에는 발행자와 소비자가
없어야 합니다. A가 중단돼도 B의 스트림 정보 조회와 메시지 읽기 권한만으로 검사합니다.

```sh
bin/natsduet audit "$b" --expect-sha256 "$SAVED_STANDBY_SHA256" --json
```

B 주소, 스트림 생성 시각과 설정, 순서가 있는 메시지 전체를 확인합니다.
`verify`와 같은 방식으로 순서, 주제, 사용자 헤더, 본문을 대조합니다.
전달 상태, 서버 프로세스 ID, NATS 서버 버전, 도구가 붙인 발행 조건과 원래 시각은
제외합니다. 설정을 변경하거나 스트림을 다시 만들었다면 새로 검토합니다.

오프라인 묶음 v0.1.0-rc.2를 포함한 이전 natsduet으로 저장한 값에는 B의 NATS 버전도
들어 있습니다. `audit`은 이 값도 계속 받지만, B의 NATS 버전이 바뀌면 불일치로
보고합니다. B의 NATS를 업그레이드하기 전에 현재 natsduet으로 `plan`을 실행하고 양쪽이
일치하는지 확인한 뒤 새 `standby_sha256`을 저장하세요. 이미 업그레이드했다면 A를 사용할
수 있을 때 같은 절차를 진행하세요. 새 NATS 버전이 기본으로 켜는 설정은 여전히 설정
변경으로 봅니다.

종료 코드 0과 `verified: true`를 모두 확인하세요. 불일치는 1입니다.
중간 누락, 활성 소비자, 지원하지 않는 정책이나 읽기 오류는 JSON 없이 1로
끝날 수 있습니다. 잘못된 사용은 2입니다. 불일치를 없애기 위해 기준을
초기화하지 마세요. 이후 성공 요청을 대조하고 A 격리를 확인한 뒤 운영자가
구독과 발행을 승인합니다.

[두 VM 실험](tests/two-guest.json)에서는 A의 JetStream을 정지하고
WireGuard를 통해 B의 메시지 3개를 검증했습니다. 기존 시험 스트림에
추가된 메시지 한 개와 보관용 스트림의 중간 누락을 각각 감지했습니다.

[Ubuntu에서 실행한 시험](tests/ubuntu/two-guest.json)에서는 **양쪽 모두 메시지가 네 개**였고
`pending_messages`도 0이었습니다. 그런데 내용을 대조하니 `divergent_messages`가
나왔습니다. 개수만 보면 놓치는 차이입니다.

## 검증 범위

| 관찰 결과 | 처리 |
| --- | --- |
| B의 1번째부터 N번째까지 모두 일치 | A의 나머지만 제안 |
| B가 앞서거나 내용이 다름, 소비자가 있음, 보존 한도로 기존 메시지를 잃을 수 있음 | 작업 중단 |
| 중간 삭제, 초기화, 시작 번호 변경, 미러 또는 변환 설정 | 재생 거부 |
| 모두 일치 | 쓰기 생략 |

- 순서, subject, 본문, 애플리케이션 헤더의 값과 순서를 비교합니다.
  고유한 `Nats-Msg-Id`는 보존합니다. 그 밖의 예약된 `Nats-*` 헤더와 중복 ID는
  거부하고, 오류에 메시지 순서 번호와 헤더 이름을 표시합니다. 서버 시각, 소비자
  진행 위치, 설정, 접근 정책은 복사하지 않습니다.
- NATS는 [발행 조건 헤더](https://docs.nats.io/learn/jetstream/advanced-publishing)인
  `Nats-Expected-Stream`, `Nats-Expected-Last-Sequence`,
  `Nats-Expected-Last-Subject-Sequence`,
  `Nats-Expected-Last-Subject-Sequence-Subject`, `Nats-Expected-Last-Msg-Id`를
  메시지와 함께 저장합니다. A가 메시지를 받을지 정할 때만 쓰이므로 복사하지 않습니다.
  B에는 스트림과 직전 순서 번호 조건을 새로 넣습니다. `verify`, `check`, `audit`은
  양쪽 모두에서 이 다섯 헤더를 비교하지 않습니다. 소비자가 받는 subject와 본문,
  나머지 헤더는 같습니다. 애플리케이션이 다섯 헤더 중 하나를 직접 읽는다면 B에서는
  값이 다르거나 없습니다.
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

위 실습은 `main` 기준입니다. [오프라인 묶음 v0.1.0-rc.2](https://github.com/fjvbn2003/duet-lab/releases/tag/v0.1.0-rc.2)에는 이전 버전의 `natsduet`이 들어 있습니다. 그 묶음에서는 동봉한 안내를 따르세요.

같은 시리즈의 두 노드 도구: [pgduet](https://github.com/fjvbn2003/pgduet/blob/main/README.ko.md) (PostgreSQL) · [mariaduet](https://github.com/fjvbn2003/mariaduet/blob/main/README.ko.md) (MariaDB) · [valkeyduet](https://github.com/fjvbn2003/valkeyduet/blob/main/README.ko.md) (Valkey) · [clickduet](https://github.com/fjvbn2003/clickduet/blob/main/README.ko.md) (ClickHouse) · [etcdduet](https://github.com/fjvbn2003/etcdduet/blob/main/README.ko.md) (etcd) · [weedduet](https://github.com/fjvbn2003/weedduet/blob/main/README.ko.md) (SeaweedFS) · [sqliteduet](https://github.com/fjvbn2003/sqliteduet/blob/main/README.ko.md) (SQLite) · [couchduet](https://github.com/fjvbn2003/couchduet/blob/main/README.ko.md) (CouchDB) · [s3duet](https://github.com/fjvbn2003/s3duet/blob/main/README.ko.md) (S3) · [ociduet](https://github.com/fjvbn2003/ociduet/blob/main/README.ko.md) (OCI 이미지) · [gitduet](https://github.com/fjvbn2003/gitduet/blob/main/README.ko.md) (Git). [Duet Lab](https://github.com/fjvbn2003/duet-lab/blob/main/README.ko.md)에서 전체 도구를 비교하고 오프라인 묶음을 받을 수 있습니다.

[설치와 롤백](https://github.com/fjvbn2003/duet-lab/blob/main/docs/deployment.ko.md) · [문제 제보와 시험 결과 공유](https://github.com/fjvbn2003/natsduet/issues/new/choose) · [브랜치 전략](BRANCHING.md) · [변경 기록](CHANGELOG.md) · [보안 신고](SECURITY.md)
