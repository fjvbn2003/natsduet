# natsduet 기여 안내

[English](CONTRIBUTING.md) · [브랜치와 릴리스](BRANCHING.md) · [비공개 제보](SECURITY.md)

대기 메시지가 0건이면 B에서 소비를 시작해도 될까요?
[네 번째 메시지](https://fjvbn2003.github.io/duet-lab/cases/ko/natsduet.html#ubuntu)를
두 서버에서 읽고 답을 골라 보세요.

## 어떤 메시지부터 다시 보내야 할까요?

먼저 Linux나 macOS에서 Python 3.9 이상으로 [스트림 시험](tests/test_stream.py)을 실행하세요.
NATS 서버가 없어도 됩니다.

```sh
python3 -B -m unittest discover -s tests -p test_stream.py -k test_divergent_prefix -k test_repeated_headers
```

B의 기존 메시지가 다르거나 B가 이미 앞서 있다면 전송을 시작할 수 없습니다.
`publishes`가 비어 있는지 확인하세요. 헤더를 다룰 때는 같은 이름으로 보낸
여러 값과 메시지 ID가 복사 뒤에도 남아 있는지 봅니다.

## JetStream에서 4번 읽기

로컬 Docker에서 [시험용 NATS 서버](tests/runtime.py) 두 개를 임시 포트로
띄웁니다. 처음에는 지정된 이미지를 받을 수 있습니다. 로컬 Podman을 쓰면
`docker` 대신 `podman`을 지정하세요.

```sh
RUNTIME=docker make integration
```

[주문을 보내는 순서](tests/integration.py)를 따라가 보세요. 세 건까지 일치한 뒤
B에 `preserve`를 먼저 보냅니다. 이때는 `target_ahead`입니다. A에 `different`를
보내면 양쪽이 네 건씩인데도 본문은 달라집니다.

마지막 JSON의 `divergent`에서 `pending_messages`는 0이지만 `healthy`는 `false`이고
이유는 `divergent_messages`입니다. 앞서 일치했던 세 건은 주제를 바꿔 보관용 스트림에 다시 발행했습니다.
`audit_without_source.metrics.messages`가 3인지 확인하세요.

## 시작하기

1. [이슈 목록](https://github.com/fjvbn2003/natsduet/issues)에서 같은 작업을 확인하세요.
   사용한 버전, 명령, 예상 결과와 실제 결과를 합성 데이터로 적어 주세요.
2. 포크의 최신 `main`에서 작은 작업 브랜치를 만드세요.
3. 아래 오프라인 검사를 실행하세요. 버그가 있다면 먼저 시험으로 재현한 뒤 고치세요.
4. 시험 데이터로 변경 동작을 확인하고 원본의 `main`으로 PR을 보내세요.
   데이터에 미치는 영향, 테스트 결과, 이전 버전 호환성과 되돌리는 절차를 적어 주세요.
   초안 PR로 일찍 피드백을 받아도 좋습니다.

## 오프라인 검사

```sh
make lint test
```

`tests/test_demo.py`에서 빈 홈 디렉터리로 실습을 실행하고 [한국어](README.ko.md)와 [영어](README.md) 안내의 출력과 대조합니다. 동작이 달라졌다면 `python3 -B tests/demo.py`와 `python3 -B tests/demo.py --lang ko`를 각각 실행하고 결과와 이유를 두 문서에 함께 반영하세요. 실제 주소나 인증 정보는 예제에 넣지 마세요.

## 안전 기준

서비스 노드는 두 개로 유지합니다. 별도 관찰자는 테스트 결과만 수집합니다.
상태 이상을 감지해도 자동으로 쓰기 노드를 승격하거나 교체하거나 지우지 않습니다.
복구 변경에는 거부되는 경우, 성공하는 경우, 중단 후 재시도를 포함하세요.
판단할 수 없을 때에는 양쪽 원본을 보존하세요. 공개 자료에서 식별자, 인증 정보,
내부 주소와 로컬 경로를 제거하세요. 취약점은 [비공개 절차](SECURITY.md)로 알려 주세요.
