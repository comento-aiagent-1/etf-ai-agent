# ETF AI 상담센터

## Docker로 앱 실행

처음 실행할 때 `.env.example`을 `.env`로 복사하고 API 키를 입력합니다.
기존 `.env`가 있으면 그대로 사용합니다. Docker Desktop이 실행 중이어야 합니다.

```bash
docker compose up -d --build --wait
docker compose ps
docker compose logs --tail=50 app
```

접속: http://localhost:8501

- 앱은 `infra/Dockerfile`로 빌드하며 PostgreSQL·MongoDB가 준비되면 시작합니다.
- 컨테이너의 DB 호스트와 포트는 Compose가 서비스 이름과 내부 포트로 설정합니다.
- `.env`와 Streamlit secrets는 이미지에 포함되지 않습니다. 환경변수는 실행할 때 주입합니다.
- `data/source`는 이미지에 포함되며, `data/cache`와 `logs`는 호스트 폴더에 보존됩니다.
- DB는 기존 named volume에 보존됩니다. 데이터를 유지하려면 `docker compose down -v`를 사용하지 마세요.
- 소스를 변경한 뒤에는 위 명령으로 다시 빌드합니다. 코드 폴더는 마운트하지 않습니다.
- 8501은 로컬 인터페이스에만 공개됩니다. Azure에서는 호스트 Nginx가 이 포트로 프록시합니다.
- CORS·XSRF 보호는 활성화되어 있습니다. HTTPS 프록시에는 WebSocket 헤더 전달 설정이 추가로 필요합니다.
- 직접 의존성은 로컬 환경의 버전으로 고정했습니다. 전이 의존성까지 고정한 lock 파일은 아닙니다.

새 DB에 최초 데이터를 넣을 때만 다음 순서로 실행합니다. 임베딩 생성은 OpenAI API를 호출합니다.

```bash
docker compose exec app python build_database.py
docker compose exec app python build_embeddings.py
```

앱 중지: `docker compose stop app`. 전체 서비스 중지: `docker compose stop`.

> 사용자 질문을 분석하고 ETF 상품 DB·FAQ·시세·공시·뉴스를 조회하여 근거와 출처가 포함된 답변을 제공하는 AI 에이전트 챗봇

## Azure 운영 Compose와 데이터 보존

### GitHub Actions에서 이미지 게시

`.github/workflows/deploy.yml`은 `dev`·`main` push 시 이미지를 빌드하고,
그 이미지 안에서 외부 네트워크 없이 단위 테스트를 실행한 뒤 GHCR에 게시합니다.
PR에서는 빌드·테스트만 실행합니다. 수동 실행도 가능하지만 이미지는 `dev`·`main`에서만 게시합니다.
`dev`에서 `main`으로 PR을 병합하면 `main` push 이벤트로 이미지 게시 후 Azure SSH 배포를 실행합니다.
`dev` push는 이미지 게시까지만 수행하며, PR과 수동 실행에서는 운영 배포하지 않습니다.
배포 조건은 `main` push로 고정되어 있습니다. 직접 push도 배포되므로 `main` 브랜치를 PR 병합만 허용하도록 보호하세요.

- 별도 API 키나 PAT를 GitHub Secrets에 등록할 필요가 없습니다. 게시에는 자동 제공되는 `GITHUB_TOKEN`과 `packages: write` 권한을 사용합니다.
- 조직 정책에서 Actions와 패키지 생성을 허용해야 합니다. 기존 패키지에 게시 권한 오류가 나면 패키지 설정의 Manage Actions access에서 이 저장소에 쓰기 권한을 부여합니다.
- 이미지 경로: `ghcr.io/comento-aiagent-1/etf-ai-agent:<40자리 커밋 SHA>`.
- 성공한 Actions 실행의 Summary에서 `APP_IMAGE=...` 값을 복사해 VM `.env`에 넣습니다.
- `latest` 태그는 게시하지 않습니다. 운영 반영할 커밋의 SHA를 직접 선택합니다.
- private GHCR 이미지라면 VM에서 `read:packages` 권한의 PAT(classic)로 먼저 로그인해야 합니다. 조직 SSO가 있다면 토큰 승인도 필요합니다.

```bash
# Azure Bash: GitHub 사용자명과 PAT를 대화형으로 입력 (토큰은 화면에 표시하지 않음)
read -r -p 'GitHub username: ' GHCR_USER
read -r -s -p 'GHCR read token: ' GHCR_READ_TOKEN
printf '\n'
printf '%s' "$GHCR_READ_TOKEN" | docker login ghcr.io -u "$GHCR_USER" --password-stdin
unset GHCR_READ_TOKEN
```

로그인은 배포 명령과 같은 Linux 사용자로 수행합니다. 실제 API 키는 VM의 `.env`에만 보관합니다.

### Azure SSH 자동 배포 최초 설정

자동 배포는 기존 `/opt/etf-ai-agent/compose.prod.yaml`과 `.env`를 사용합니다.
VM에서 첫 수동 배포와 해당 Linux 사용자의 GHCR 로그인을 완료해야 합니다.
VM에 Bash, Python 3, flock, Docker Compose가 필요합니다. Ubuntu 기본 구성과 앞의 설치 절차를 기준으로 합니다.
워크플로는 DB·Nginx·스키마를 갱신하지 않고 앱만 교체합니다. 운영 Compose 변경은 별도 검토 후 VM에 반영하세요.

**1. GitHub Environment:** 저장소 Settings → Environments에서 `production`을 생성하고,
Deployment branches and tags에서 Selected branches and tags를 선택하고 Branch `main`만 허용합니다. 기존 `dev` 허용 규칙은 제거하세요.

**2. Azure OIDC:** Azure Portal → Microsoft Entra ID → App registrations에서 배포용 앱을 등록합니다.
Certificates & secrets → Federated credentials → Add credential → GitHub Actions를 선택합니다.
Organization=`comento-aiagent-1`, Repository=`etf-ai-agent`, Entity type=`Environment`, Environment=`production`으로 설정합니다.
Subject는 `repo:comento-aiagent-1/etf-ai-agent:environment:production`, Audience는 `api://AzureADTokenExchange`입니다.
Client secret은 만들지 않습니다. 앱 등록·역할 할당이 구독 정책상 제한되면 Azure 관리자에게 해당 설정을 요청해야 합니다.
VM에 연결된 NSG → Access control (IAM)에서 이 앱의 서비스 주체에 **Network Contributor** 역할을
**해당 NSG 리소스 범위로만** 부여합니다. 전체 구독 범위 권한은 필요하지 않습니다.

**3. GitHub Environment `production`의 Secrets:**

| 이름 | 값 |
| --- | --- |
| `VM_HOST` | `4.230.18.14` |
| `VM_USER` | `azureuser` |
| `SSH_PRIVATE_KEY` | 해당 VM에 등록된 SSH 개인 키 전체 (BEGIN/END 줄 포함) |
| `SSH_KNOWN_HOSTS` | 신뢰하는 경로로 확인한 서버 호스트 공개 키 한 줄 |
| `AZURE_CLIENT_ID` | 앱 등록의 Application (client) ID |
| `AZURE_TENANT_ID` | Directory (tenant) ID |
| `AZURE_SUBSCRIPTION_ID` | Azure for Students 구독 ID |

이미 신뢰하고 접속한 VM의 Ubuntu 터미널에서 다음으로 `SSH_KNOWN_HOSTS` 값을 만듭니다.
이 파일은 서버 **공개 키**이며 클라이언트 개인 키와 다릅니다.

```bash
printf '4.230.18.14 '
cut -d ' ' -f 1,2 /etc/ssh/ssh_host_ed25519_key.pub
```

**4. Environment Variables:** `AZURE_NSG_NAME`과 `AZURE_NSG_RESOURCE_GROUP`에 VM에 연결된
NSG 이름과 그 NSG의 리소스 그룹 이름을 등록합니다. 기존 `DEPLOY_BRANCH` 변수가 있다면 삭제해도 됩니다. 워크플로에서 사용하지 않습니다.

GitHub 호스팅 runner IP는 실행마다 달라집니다. 워크플로는 OIDC로 Azure에 인증하고 runner의 IPv4 `/32`만
허용하는 임시 SSH 규칙을 생성한 뒤 배포 후 제거합니다. 내 IP의 기존 SSH 규칙은 유지합니다.
서브넷에 별도 NSG가 있거나 UFW에서 SSH를 내 IP로만 제한했다면 추가 네트워크 구성이 필요합니다.
임시 규칙은 빈 우선순위 3000~3999를 사용하므로 더 높은 우선순위의 차단 규칙이 없어야 합니다.
runner 강제 종료나 Azure 장애로 정리가 실패하면 NSG의 `gha-ssh-<run_id>-<attempt>` 규칙을 수동으로 제거하세요.

**5. 검증:** `dev` PR 병합 시 `image`만 실행되고 `deploy`는 skipped인지 확인합니다.
이후 `dev` → `main` PR을 병합하면 Actions의 `image`와 `deploy`가 모두 성공하는지 확인합니다.
배포는 이미지를 내려받고 앱만 재생성하여 healthcheck를 기다립니다. 성공 후 `.env`의 `APP_IMAGE`만 갱신하며,
실패하면 이전 로컬 이미지로 롤백을 시도하고 작업을 실패 처리합니다. DB 볼륨과 API 키는 유지합니다.
healthcheck는 프로세스 준비 상태 검사이며 실제 RAG 질의 성공을 보장하지 않으므로 HTTPS 화면에서도 질문을 확인하세요.
컨테이너 교체 시 기존 채팅 세션이 끊길 수 있습니다. 동시에 두 배포가 실행되지 않도록 직렬화되어 있습니다.

`compose.prod.yaml`은 독립된 운영 설정입니다. 로컬 `compose.yaml`과 합쳐 실행하지 않습니다.
아래 명령은 **Azure Ubuntu의 Bash**에서 실행합니다. GHCR에 이미지가 게시된 이후에 사용합니다.

배포 폴더 `/opt/etf-ai-agent`에는 다음 파일이 필요합니다.

```text
compose.prod.yaml
.env                   # .env.prod.example을 복사하고 실제 값을 입력
database/schema.sql
```

`.env`의 `APP_IMAGE`에 GHCR 이미지의 커밋 SHA 태그를 지정하고 API 키와 새 DB 비밀번호를 입력합니다.
비밀번호가 빈 값이면 Compose가 실행을 거부합니다. `$`, `#`가 포함된 값은 작은따옴표로 감쌉니다.
운영 자격증명은 Git 또는 이미지에 넣지 않습니다. 개인 GHCR 패키지는 VM에서 먼저 `docker login ghcr.io`가 필요합니다.

```bash
cd /opt/etf-ai-agent
chmod 600 .env
docker compose -f compose.prod.yaml config --quiet
docker compose -f compose.prod.yaml pull
docker compose -f compose.prod.yaml up -d --no-build --wait
docker compose -f compose.prod.yaml ps
curl -fsS http://127.0.0.1:8501/_stcore/health
```

- 프로젝트 이름은 `etf-ai-agent-prod`로 고정되어 폴더 이름 변경에도 볼륨 이름이 유지됩니다. 운영에서 `-p`나 `COMPOSE_PROJECT_NAME`으로 바꾸지 마세요.
- PostgreSQL·벡터는 `etf-ai-agent-prod_postgres_data`, MongoDB는 `etf-ai-agent-prod_mongo_data`와 `etf-ai-agent-prod_mongo_config`에 저장됩니다.
- 캐시·파일 로그는 `etf-ai-agent-prod_app_cache`, `etf-ai-agent-prod_app_logs`에 저장됩니다. 새 볼륨은 이미지 디렉터리의 UID 10001 소유권을 이어받습니다.
- DB 포트는 호스트에 공개하지 않습니다. 앱만 `127.0.0.1:8501`에 연결하며 이후 호스트 Nginx에서 접근합니다.
- 컨테이너 출력 로그는 서비스별 파일 10MB × 3개로 순환합니다. 앱 로그 볼륨의 파일은 별도 보관 정책이 필요합니다.
- 기존 볼륨이 있으면 `.env` 수정만으로 DB 이름·사용자·비밀번호가 변경되지 않습니다. DB 내부 변경과 앱 설정 변경을 함께 진행해야 합니다.
- `database/schema.sql`은 빈 PostgreSQL 볼륨의 최초 초기화 때만 실행됩니다. 이후 스키마 변경은 백업 후 별도 마이그레이션으로 적용합니다.
- 새 운영 DB에는 상품·FAQ·벡터가 없습니다. 최초 1회 데이터 적재·임베딩 생성 또는 기존 DB 백업 복원이 필요합니다.

### 재배포와 보존 확인

`.env`의 `APP_IMAGE`를 새 SHA로 변경한 뒤 앱만 갱신합니다.

```bash
docker compose -f compose.prod.yaml pull app
docker compose -f compose.prod.yaml up -d --no-deps --no-build --wait app
```

전후 상품·FAQ·벡터 개수와 MongoDB 요청 로그를 비교하고 실제 질문으로 확인합니다.
문제가 있으면 `APP_IMAGE`를 이전 SHA로 되돌리고 같은 명령을 실행합니다. DB 스키마 변경은 이미지 롤백과 별개입니다.
`stop`, `down`과 컨테이너 재생성은 named volume을 유지합니다. **`down -v`나 해당 볼륨 삭제는 데이터를 지웁니다.**
볼륨은 백업이 아니며 VM·디스크 삭제에 대비해 백업을 VM 외부에도 보관해야 합니다.

### DB 백업과 복원

아래는 쓰기 작업을 잠시 멈춘 상태에서 두 DB를 백업하는 예시입니다. 수동 적재·임베딩 작업도 중지합니다.
PostgreSQL은 앱 DB 전체, MongoDB는 인증정보를 포함한 전체 DB를 백업하므로 파일 접근을 제한합니다.

```bash
cd /opt/etf-ai-agent
set -e
umask 077
backup_dir="backups/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$backup_dir"
docker compose -f compose.prod.yaml stop app
trap 'docker compose -f compose.prod.yaml start app' EXIT
docker compose -f compose.prod.yaml exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$backup_dir/postgres.dump"
docker compose -f compose.prod.yaml exec -T mongodb sh -c 'mongodump --username "$MONGO_INITDB_ROOT_USERNAME" --password "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin --archive --gzip' > "$backup_dir/mongodb.archive.gz"
docker compose -f compose.prod.yaml start app
trap - EXIT
```

백업 파일을 별도 Azure Blob Storage 등으로 복사하고 정기적으로 복원 검증합니다.
복원은 **새 격리 환경의 빈 DB**에서 먼저 수행합니다. 기존 데이터에 덮어쓰지 마세요.
PostgreSQL 초기화가 만든 스키마와 충돌하지 않도록 새 대상 DB를 비운 뒤 다음을 실행합니다.
이때 DB 이름·비밀번호 등은 복원 대상 환경의 `.env`를 사용합니다.

```bash
# 빈 복원 대상 DB에서만 실행 (Bash)
docker compose -f compose.prod.yaml exec -T postgres sh -c 'pg_restore --exit-on-error --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$backup_dir/postgres.dump"
docker compose -f compose.prod.yaml exec -T mongodb sh -c 'mongorestore --username "$MONGO_INITDB_ROOT_USERNAME" --password "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin --archive --gzip --nsExclude="admin.*" --nsExclude="config.*" --nsExclude="local.*"' < "$backup_dir/mongodb.archive.gz"
```

MongoDB 복원은 대상 환경의 관리자 계정을 유지합니다. 앱 DB 이름을 변경했다면 MongoDB 복원 시 `--nsFrom`·`--nsTo`로 이름을 매핑해야 합니다.

코멘토 AI 에이전트 개발 부트캠프 팀 프로젝트입니다.

2주차 개인 프로토타입을 바탕으로 팀 공용 개발 환경을 구성하고, ETF 정보·공시·뉴스 기능을 하나의 코드베이스로 통합했습니다.

고객사 내부 자료는 제공받지 않았으며, 공개 API와 공개 자료 기반 샘플 데이터로 구현했습니다.

**제출 기준일: 2026-11-21**

---

## 1. 프로젝트 개요

| 항목 | 내용 |
| --- | --- |
| 프로젝트명 | ETF AI 상담센터 |
| 목적 | ETF 개념·상품정보·시세·공시·뉴스에 대한 근거 기반 질의응답 |
| 주요 사용자 | ETF 개념과 상품정보를 확인하려는 사용자 |
| 화면 | Streamlit |
| 프레임워크 | LangChain |
| LLM | OpenAI API, `gpt-5.4-mini` |
| 상품·FAQ 저장 | PostgreSQL |
| 벡터 검색 | PostgreSQL pgvector |
| 요청 로그 | MongoDB |
| 로컬 실행 환경 | Python 가상환경, Docker Compose |
| 배포 플랫폼 | Microsoft Azure VM, Docker Compose, Nginx |
| GitHub | https://github.com/comento-aiagent-1/etf-ai-agent |

### 핵심 원칙

- 조회한 자료를 근거로 답변합니다.
- 가격·NAV에는 자료 기준일과 출처를 표시합니다.
- 기준일 종가를 실시간 가격으로 표현하지 않습니다.
- 확인되지 않은 상품정보와 수치를 추측하지 않습니다.
- 공시 제목만으로 구체적인 변경 내용을 단정하지 않습니다.
- 공개 자료 기반 샘플 서비스를 고객사 내부 DB 연동 서비스로 표현하지 않습니다.
- 특정 상품의 매수·매도를 추천하지 않습니다.

---

## 2. 주요 기능 구현 현황

| 기능 | 상태 | 내용 |
| --- | --- | --- |
| Streamlit 챗봇 화면 | 구현 완료 | FAQ 검색·카테고리 목록, 직접 질문 입력, 대화 화면 제공 |
| 설명 수준 맞춤 | 구현 완료 | 입문·초급·중급·고급 수준을 선택하고 질문에 적힌 수준도 우선 반영 |
| 하이브리드 라우터 | 구현 완료 | 명확한 질문은 규칙으로 빠르게 분류하고 애매한 질문만 LLM으로 분석 |
| ETF 상품 DB | 구현 완료 | 공개 자료 기반 ETF 상품 20개 저장 |
| FAQ DB | 구현 완료 | ETF 개념·가격·거래·비용·위험 FAQ 75개 저장 |
| ETF 상품 검색 | 구현 완료 | 상품명 또는 종목코드로 PostgreSQL 조회 |
| FAQ 검색 | 구현 완료 | 질문과 관련된 FAQ를 검색해 답변 근거로 활용 |
| ETF 시세 조회 | 구현 완료 | 공공데이터 API에서 최근 기준일 종가·NAV 조회 |
| DART 공시 조회 | 구현 완료 | 관련 공시 제목·접수일·원문 링크 제공 |
| 복합 도구 호출 | 구현 완료 | 시세와 공시를 함께 요청하면 두 도구 동시 호출 |
| 조회 결과 검증 | 구현 완료 | 상품명·날짜·수치·출처·공시 링크 검사 |
| 출처 표시 | 구현 완료 | 답변에 공식 자료 출처와 링크 표시 |
| 응답시간 기록 | 구현 완료 | 질문 원문 없이 처리 단계별 시간·사용 도구·캐시 적중 여부를 MongoDB로 기록 |
| 독립 최종 검토 에이전트 | 추후 과제 | 최종 답변의 컴플라이언스와 출처를 별도 검토 |
| 뉴스 검색 | 구현 완료 | Google 뉴스 RSS로 최근 기사 제목·언론사·날짜·링크 제공 (API 키 불필요) |
| 클라우드 배포 | 구현 완료 | `main` 병합 시 GitHub Actions를 통해 Azure VM에 자동 배포 |

---

### FAQ와 설명 수준

사이드바에서 PostgreSQL에 등록된 FAQ를 카테고리별로 탐색할 수 있습니다.
DB 목록 조회에 실패하면 원본 CSV 목록을 표시합니다. 목록 검색은 키워드로
필터링하며, 하단 채팅 입력창의 자유 질문은 벡터 검색으로 관련 FAQ를 찾습니다.
사이드바에서 초급·중급·고급을 선택하면 해당 수준으로 답변합니다.
선택하지 않으면 질문에 적은 수준을 참고하며 기본은 초급입니다.
답변의 근거와 검증 기준은 모든 수준에서 동일하며, 출처가 있는 자료를 찾지 못하면
확인할 수 없다고 안내합니다. 조회 결과의 출처와 날짜는 답변 아래에서 확인할 수 있습니다.

---

### 팀 구성 및 역할

| 팀원 | 역할 | 주요 담당 업무 |
| --- | --- | --- |
| 조병관 | DS·팀장 | ETF 정보·공시 에이전트 개발 및 개선, 팀 진행 관리 |
| 김도윤 | PO | FAQ 전문 에이전트 개발 |
| 장나영 | AI 엔지니어 | 뉴스 에이전트 개발, 로그 개인정보 보호(질문 원문 미저장·마스킹·90일 자동 삭제), 상품명 오타·유사 표현 검색 |
| 한규진 | AI Solutions Architect·클라우드 엔지니어 | DB 구축, Docker 기반 공통 개발 환경 구성, 설정 안내, Azure 배포 및 운영 자동화 |

기능별 개발은 각 담당자의 브랜치에서 진행하고, 공용 `dev` 브랜치에 병합하는 방식으로 협업했습니다.

---

## 3. 과제 요구사항별 진행 현황

| 과제 요구사항 | 진행 상태 | 수행 내용 및 남은 작업 |
| --- | --- | --- |
| 팀 GitHub 저장소 구성 | 완료 | 팀 공용 저장소와 기능별 브랜치 운영 |
| 개인 프로토타입 통합 | 완료 | ETF 정보·시세·공시·뉴스·FAQ 기능을 하나의 실행 흐름으로 통합 |
| 역할 분담 | 완료 | 개발·DB·설계·클라우드 준비 업무 분담 |
| 개인 피드백 반영 | 완료 | 상품 정규화, DB 선확인, 결과 검증, 캐싱, 대화 문맥, 로그 비식별화, RAG 평가 반영 |
| 인증정보 관리 | 완료 | `.env` 추적 제외, 운영 자격증명은 GitHub Environment와 Azure VM 환경변수로 관리 |
| 클라우드 배포 | 완료 | Docker 이미지 빌드·테스트 후 Azure VM 자동 배포 및 HTTPS 외부 접속 구성 |

### 제출 범위

이번 제출물은 ETF 정보·시세·공시·뉴스·FAQ를 통합한 팀 프로토타입이며,
로컬 Docker Compose와 Azure 운영 환경에서 실행할 수 있습니다.

---

## 4. 현재 구현 구조

현재 실행 구조는 규칙 기반 빠른 라우터가 명확한 질문을 먼저 분류하고,
애매한 질문만 LLM 라우터가 분석한 뒤 필요한 전문 기능을 선택하는 방식입니다.
상품·FAQ·시세·공시·뉴스 기능은 모듈로 분리되어 있으며, 조회 결과를 검증한 뒤 답변 생성 단계에 전달합니다.

```text
사용자 질문
    ↓
Streamlit
    ↓
규칙 기반 라우터 → 필요할 때 LLM 라우터
    ├─ ETF 상품 검색
    │    └─ PostgreSQL ETF 상품 DB
    │
    ├─ ETF 시세 조회
    │    └─ 상품 DB에서 정식 상품 확인
    │         └─ 금융위원회 시세 API
    │
    ├─ 공시 검색
    │    └─ 상품 DB에서 상품명·운용사 확인
    │         └─ DART 회사 고유번호 캐시
    │              └─ DART 공시 API
    │
    ├─ 뉴스 검색
    │    └─ Google 뉴스 RSS
    │
    └─ 기존 FAQ 검색
         └─ PostgreSQL pgvector
    ↓
조회 결과를 근거로 답변 생성
    ↓
출처·자료 기준일·원문 링크 표시

요청 처리 결과
    └─ MongoDB request_logs 저장
```

ETF 시세·공시 결과는 검증 함수를 거쳐 답변 근거로 사용합니다.

현재의 조회 결과 검증은 최종 자연어 답변 전체를 검토하는 독립 검토 에이전트와는 구분됩니다.

Azure 운영 구성과 CI/CD 흐름을 포함한 상세 구조는 [아키텍처 문서](docs/architecture.md)를 참고하세요.

---

## 5. 전문 에이전트별 구현 내용

### 5.1 ETF 정보 에이전트

**담당: 조병관 / 상태: dev 병합 완료**

ETF 상품 기본정보와 최근 자료 기준일의 종가·NAV를 조회합니다.

- PostgreSQL 상품 DB 기반 상품정보 검색
- `KODEX200`, `코덱스 200`, `069500` 등의 입력 정규화
- DB에서 정식 상품명·종목코드를 확정한 뒤 시세 API 호출
- 상품 DB의 빈 항목을 응답에서 `미확인`으로 표시
- 종가·NAV·자료 기준일·출처 반환
- `real_time: false`로 비실시간 자료임을 명시
- DB에서 확인되지 않는 상품은 조회 불가 처리
- 한국 날짜 기준 동일 상품의 시세 조회 결과 캐싱

주요 파일:

```text
agent_tools.py
api_tools.py
etf_api.py
result_validator.py
src/services/product_catalog.py
src/services/time_service.py
```

### 5.2 공시 에이전트

**담당: 조병관 / 상태: dev 병합 완료**

상품명과 운용사를 확인한 뒤 DART에서 관련 공시 후보를 조회합니다.

- PostgreSQL에서 정식 상품명·운용사 확인
- 운용사명으로 DART 회사 고유번호 조회
- 회사 고유번호 목록을 로컬 캐시에 저장하고 재사용
- 기존 일부 KODEX 상품 중심의 제한 구조 확장
- 공시 제목·날짜·원문 링크 제공
- 상품명과 공시 제목의 일치 여부를 보수적으로 확인
- 공시 날짜·검색 기간·DART 원문 링크 검증
- 공시 제목만으로 변경 내용 추측 금지
- 한국 시간 기준 검색 기간 계산

검색 결과는 다음처럼 구분합니다.

| 상태 | 의미 |
| --- | --- |
| `found` | 상품명이 일치하는 공시 후보를 찾음 |
| `no_results` | 검색을 완료했지만 일치하는 공시가 없음 |
| `search_incomplete` | 검색 범위 전체를 확인하지 못한 상태 |

`search_complete`는 전체 검색 완료 여부를 나타냅니다. 후보를 찾았더라도 건수 제한에 도달해 검색을 멈췄다면 전체 검색은 미완료일 수 있습니다.

주요 파일:

```text
dart_api.py
api_tools.py
result_validator.py
src/services/product_catalog.py
src/services/time_service.py
```

### 5.3 뉴스 에이전트

**담당: 장나영 / 상태: `dev`·`main` 통합 및 배포 완료**

Google 뉴스 RSS를 통해 ETF 관련 최근 뉴스를 검색하고, 기사 제목·언론사·날짜·링크를 챗봇 화면에 제공합니다.

- 최근 7일 기사를 찾고, 없으면 30일까지 넓혀 최대 5건 제공
- 제목에 상품명이 정확히 들어간 기사를 먼저 보여주고, 상품명 뒤에 다른 글자가 붙은 기사(예: `KODEX 200타겟위클리커버드콜`)는 다른 상품으로 판단해 뒤로 정렬
- 기사 제목·날짜·링크 도메인을 코드로 검증한 결과만 답변에 사용
- 기사 본문은 수집하지 않으며, 제목만으로 내용이나 전망을 추측하지 않음
- 첫 화면 뉴스 예시 카드와 사용한 뉴스 도구 이름 표시
- 뉴스 조회(`news_api.py`)와 도구·검증(`news_tools.py`)을 분리해 다른 뉴스 API로 바꿀 때 `news_api.py`만 교체

**데이터 소스 선정:** 네이버 검색 API는 개발자센터 신규 신청이 중단되고 네이버클라우드 API HUB로 이관되어 결제수단 등록이 필요했습니다. Guardian·NYT·Yahoo Finance도 검토했으나 영어 기사 위주라 국내 ETF 기사가 거의 없어, 키 없이 사용할 수 있는 Google 뉴스 RSS를 프로토타입용 공개 데이터 소스로 선택했습니다. 상업 서비스에서는 공식 뉴스 API로 교체해야 합니다.

**트러블슈팅 – 뉴스 링크 깨짐:** Google 뉴스 링크는 300자가 넘어, LLM이 답변에 옮겨 쓰는 과정에서 글자가 바뀌거나 링크가 끊겼습니다. LLM에는 `NEWS_LINK_xxxxxxxx` 형태의 짧은 토큰만 전달하고, 답변이 완성된 뒤 코드가 원래 링크로 복원하도록 해결했습니다. 토큰 매핑은 상담 요청 범위에서만 유지해 서버 재시작이나 다중 인스턴스에서도 링크가 깨지지 않습니다.

주요 파일:

```text
news_api.py
news_tools.py
check_news.py
consultation.py
```

### 5.4 FAQ 전문 에이전트

**담당: 김도윤 / 상태: `dev`·`main` 통합 및 테스트 완료**

FAQ 75개와 pgvector 검색 도구를 활용하는 FAQ Agent 인터페이스를 개발했습니다.

담당자 공유 기준 구현 내용:

- `faq_agent.py`에서 기존 `search_faq` 도구 호출
- `success`, `message`, `results`, `sources` 반환 형식 구성
- 질문 길이 1~1000자 검증
- 결과 없음·검색 오류·비정상 도구 응답 처리
- FAQ 출처 메타데이터 정리
- 정상·오류·입력 검증 테스트 코드 작성
- OpenAI·PostgreSQL 선택형 연동 테스트 작성
- FAQ 카테고리·질문·키워드 검색 화면 개발
- 초급·중급·고급 설명 수준 선택 기능과 세션 내 답변 평가
- 진단 로그 및 연동 문서 작성

Mock 기반 상담·회귀 테스트와 Streamlit AppTest를 실행했고,
실제 OpenAI·PostgreSQL·pgvector 연동 테스트도 통과했습니다.

### 5.5 상품명 오타·유사 표현 검색

**담당: 장나영 (운용사·숫자 단서 기반 후보 확장: 조병관) / 상태: `dev`·`main` 통합 및 배포 완료**

정확한 상품명을 입력하지 않아도 올바른 ETF를 찾도록 `src/services/product_catalog.py`의 상품명 확정 단계를 개선했습니다. 시세·공시·뉴스·상품정보 조회 전에 `consultation.py`에서 상품명을 한 번 확정하며, 확인되지 않은 후보는 조회 도구에 전달하지 않습니다.

1. 기존 정규화 우선: 종목코드, 정식 상품명, 한글 브랜드(코덱스→KODEX), 띄어쓰기·대소문자 차이
2. 못 찾으면 오타 후보 검색: 편집 거리 유사도(글자 삽입·삭제·바꾸기·순서 뒤바뀜)와, 상품명에 글자가 순서대로 들어 있는지 확인
3. 자연어 단서 검색: 운용사·브랜드·숫자·기초지수 단서를 조합해 DB의 실제 상품 후보만 생성
4. 결과 처리
   - 정확 일치 또는 안전한 고신뢰 오타는 정식 상품으로 연결하고 "'COXEX200'을(를) 'KODEX 200'(으)로 해석했습니다"라고 안내
   - `코덱스 2000`처럼 브랜드·문자는 같고 숫자 한 자리만 추가·누락된 고유 후보는 `KODEX 200`으로 교정
   - `HANAR0 200`처럼 문자 O와 숫자 0을 혼동했거나 후보가 애매하면 조회하지 않고 확인 질문을 표시
   - 후보가 여러 개이면 최대 3개의 DB 후보만 LLM에 전달합니다. LLM은 후보 밖의 상품을 만들 수 없으며, 한 후보를 선택해도 바로 조회하지 않습니다.
   - 사용자가 "맞아요"라고 확인하면 직전 질문의 시세·공시·뉴스·상품정보 의도를 복원하고 정식 상품명으로 조회
   - 확인 전에는 상품정보·시세·공시·뉴스 도구를 호출하지 않음
   - 숫자가 다른 상품(예: `KODEX 300`)은 `KODEX 200`으로 임의 교정하거나 후보로 제시하지 않음
   - DB에 없는 상품(예: `KODEX 레버리지`, `KODEX 200선물인버스2X`)은 비슷한 상품으로 연결하지 않음
   - 종목코드는 오타로 추정하지 않음(`069501`은 다른 실제 종목일 수 있음)
   - 확인 전 질문이 매수·매도·추천 요청이었다면 확인 후에도 투자 권유 제한 경로를 유지

**평가** (`py eval_product_search.py --vector`, 질문 34개: 정확한 이름·띄어쓰기·종목코드·한글 브랜드·영문/한글 오타·부분 표현·모호한 표현·DB에 없는 상품)

| 방식 | 정답률 | 오인식(다른 상품으로 연결) |
| --- | --- | --- |
| 기존 규칙 | 21/34 (62%) | 1 |
| **규칙 + 오타 대응 (적용)** | **34/34 (100%)** | **0** |
| BM25 (글자 2-gram) | 18/34 (53%) | 16 |
| 벡터 (OpenAI 임베딩) | 16/34 (47%) | 18 |
| 하이브리드 (BM25+벡터) | 17/34 (50%) | 17 |

- BM25·벡터·하이브리드는 항상 가장 비슷한 상품 하나를 고르기 때문에, DB에 없는 상품이나 모호한 표현도 엉뚱한 상품으로 연결했습니다. `COXEX200` 같은 철자 오류는 벡터 검색에서도 잘 잡히지 않아, 상품명 확정에는 편집 거리 기반 오타 대응이 더 적합했습니다. 하이브리드 검색은 문장 단위 검색(FAQ 등)에 더 맞습니다.
- 기준값은 이 평가 질문으로 정했으므로 100%는 낙관적인 수치입니다. 실제 사용자 표현과 운영 DB 상품을 추가해 계속 재검증해야 합니다.
- 위 표는 처음 평가 기준(`KODEX 300`의 정답을 '확인 요청'으로 둔 기준)의 결과입니다. 이후 숫자가 다른 표현은 미등록 상품일 수 있어 `eval_product_search.py`의 정답을 '없음'으로 바꿨으며, 이 기준으로 실행하면 기존 규칙은 22/34(65%)로 나옵니다. 오타 대응 결과(34/34, 오인식 0)는 두 기준에서 같습니다.
- 같은 기준은 `tests/test_product_typo.py`로 자동 테스트합니다.

**독립 검증** (`py eval_product_holdout.py`, 위 34문항에 없던 새 질문 32개: 띄어쓰기·한글 브랜드·부분 표현·영문/숫자 오타·모호한 표현·DB에 없는 상품)

| 결과 | 정답 | 잘못된 상품으로 연결 |
| --- | --- | --- |
| 처음 실행 | 30/32 | 1 (`코덱스200선물` → KODEX 200) |
| 수정 후 | 31/32 | 0 |

- `코덱스200선물`처럼 정식 상품명 뒤에 다른 말이 붙은 표현은 DB에 없는 다른 상품(KODEX 200선물 등)일 수 있어, 오타로 바로 연결하지 않고 확인을 요청하도록 고쳤습니다.
- 남은 1건은 `ACE 미국나스닥1OO`(숫자 0 대신 영문 O)를 찾지 못한 경우로, 다른 상품으로 연결하지는 않았습니다.
- 수정 후 수치는 이 질문을 보고 한 번 고친 결과이므로, 완전히 독립된 성능은 아닙니다.

---

## 6. 멘토 피드백 반영

| 피드백 | 반영 상태 | 내용 |
| --- | --- | --- |
| 상품 DB의 빈 값 명시 | 반영 | 응답에서 `미확인`으로 반환 |
| 상품명·종목코드 선확정 | 반영 | 정규화 및 DB 확인 후 시세·공시 조회 |
| 시세·공시 결과 검증 | 반영·개선 | 상품명, 날짜, 수치, 출처 URL, 공시 링크 확인 |
| DART 회사 고유번호 캐싱 | 반영 | 로컬 JSON 캐시 재사용 |
| 시세 결과 캐싱 | 반영 | 한국 날짜 기준 프로세스 메모리 캐시 |
| 한국 시간 기준 날짜 처리 | 일부 반영 | 시세 조회·공시 검색·결과 검증에 적용 |
| 질문별 운영 기록 | 구현 | MongoDB에 응답 시간·도구·처리 상태 등 저장 |
| 로그의 질문 원문 제거 | 반영 | 원문 대신 질문 길이·분야·요약 저장, 개인정보 마스킹, 90일 자동 삭제 |
| 최근 대화 문맥 유지 | 반영 | 최근 대화 내용을 후속 질문의 상품 대상 해석에 사용 |
| 별도 라우터 도입 | 반영 | 규칙 기반 선분류 후 필요한 전문 기능만 호출 |
| 신규 FAQ 전문 에이전트 | 반영 | 출처 기반 FAQ 검색, FAQ 탐색 화면과 CSV 대체 목록 구현 |
| 평가 데이터셋 기반 성능 비교 | 반영 | 자연어 50개·대화 문맥 33개·FAQ RAG 60개 평가 및 모델·임계값 선정 |
| 의존성 버전 고정 | 일부 반영 | 직접 의존성 버전을 고정했으며 전이 의존성 lock 파일은 후속 과제 |

---

## 7. 데이터 구성

### ETF 상품 데이터

공개 자료 기반 ETF 상품 20개를 PostgreSQL에서 관리합니다.

주요 필드:

```text
product_code
product_name
asset_manager
asset_category
underlying_index
total_fee_percent
risk_grade
listing_date
top_holdings
holdings_date
source_name
source_url
source_date
verified_at
```

원본은 CSV로 관리합니다. 20개 상품의 기초지수·총보수·위험등급·상장일·상위 구성종목과
출처·기준일을 채웠으며, 이후 변경 사항은 공식 자료를 기준으로 갱신합니다.
새 필드가 추가되거나 확인되지 않은 값이 생기면 추측하지 않고 `미확인`으로 표시합니다.

### FAQ 데이터

FAQ 원본 CSV에는 기존 25개와 국내 금융기관 공식자료를 바탕으로 확장한 50개를 포함해 총 75개가 있습니다.
로컬 개발 DB에는 75개 FAQ와 `text-embedding-3-large` 임베딩을 반영했습니다.
운영 DB도 같은 데이터와 모델로 동기화해야 합니다.
행별 출처, 기존 문항과의 차이 및 반영 절차는 [FAQ 자료 조사 기록](docs/faq_data_research.md)을 참고하세요.

- ETF 기본 개념
- 주식·일반 펀드와의 차이
- NAV·괴리율·추적오차
- 거래 방법
- 비용·분배금
- 환율 및 상품 위험
- 공시 확인 방법

FAQ 검색은 평가 결과에 따라 OpenAI `text-embedding-3-large`(1536차원)와 PostgreSQL pgvector를 사용합니다.

### 로그 데이터

저장 위치:

```text
MongoDB
└─ etf_agent
   └─ request_logs
```

개인정보 보호를 위해 **사용자 질문과 답변 원문은 저장하지 않습니다.**

| 항목 | 예시 | 설명 |
| --- | --- | --- |
| `_id` | `3f2a…` | 요청 ID |
| `session_id` | `a91c…` | 가명 대화 ID. 대화 화면마다 무작위로 만들며 실제 사용자와 연결되지 않음 |
| `created_at` | `2026-11-24T02:10:00Z` | 기록 시각 (UTC, 한국 시간은 +9시간) |
| `question_length` | `19` | 질문 글자 수 |
| `categories` | `["시세", "뉴스"]` | 질문 분야 (사용한 도구로 판단) |
| `question_summary` | `시세 · KODEX 200 / 뉴스 · KODEX 200` | 분야와 조회한 상품명으로 만든 요약 |
| `used_tools` | `["get_etf_price", "search_etf_news"]` | 사용한 도구 |
| `elapsed_seconds` | `9.085` | 응답 시간(초) |
| `status`, `result`, `error_type` | `success` | 처리 상태와 오류 유형 |

- **요약은 LLM으로 만들지 않습니다.** 에이전트가 어떤 도구를 어떤 상품명으로 호출했는지로 만들기 때문에 사용자 문장이 들어가지 않습니다. FAQ 질문은 도구 입력에 사용자 문장이 들어가므로 요약에 `FAQ`라고만 남깁니다.
- **마스킹:** 요약에 남는 텍스트에서 이메일과, 하이픈·공백으로 끊겨 있어도 숫자가 7개 이상 이어지는 값(전화번호·주민등록번호·계좌번호)을 `***`로 가립니다. 종목코드(6자리)와 상품명은 그대로 둡니다.
- **보관 기간:** `created_at` 기준으로 90일이 지난 로그는 MongoDB가 자동 삭제합니다. `.env`의 `LOG_RETENTION_DAYS`로 바꿀 수 있습니다.
- **기존 로그 정리:** 이 변경 전에 쌓인 로그에는 질문 원문이 남아 있습니다. 아래 명령은 기본적으로 개수만 확인하며, `--apply`를 붙이면 원문 항목만 지웁니다. 지운 원문은 되돌릴 수 없으므로 팀 확인 후 실행합니다.

  ```powershell
  py cleanup_log_questions.py
  py cleanup_log_questions.py --apply
  ```

- **DB 접근 권한:** 로컬에서는 관리자 계정으로 접속합니다. 배포 환경에서는 로그 DB만 읽고 쓸 수 있는 전용 계정을 만들고 `.env`의 `MONGO_APP_USERNAME`, `MONGO_APP_PASSWORD`, `MONGO_AUTH_SOURCE`에 넣으면 앱이 관리자 계정 대신 이 계정을 사용합니다.

  ```javascript
  // mongosh에서 관리자 계정으로 실행 (비밀번호는 강한 값으로 교체)
  use etf_agent
  db.createUser({ user: "etf_log_writer", pwd: "<강한_비밀번호>", roles: [{ role: "readWrite", db: "etf_agent" }] })
  ```

---

## 8. 기술 스택

| 영역 | 기술 | 사용 목적 |
| --- | --- | --- |
| 언어 | Python | API·DB·에이전트 처리 |
| 화면 | Streamlit | 챗봇 및 조회 결과 표시 |
| 프레임워크 | LangChain | LLM과 조회 도구 연결 |
| LLM | OpenAI API | 질문 해석, 도구 선택, 답변 생성 |
| 상품·FAQ DB | PostgreSQL | 정형 데이터 관리 |
| 벡터 검색 | pgvector | FAQ 의미 기반 검색 |
| 임베딩 | text-embedding-3-large (1536차원) | FAQ 검색 평가에서 hit@3 96%로 선정 |
| 로그 DB | MongoDB | 요청·응답 시간·처리 상태 기록 |
| 로컬 DB 실행 | Docker Compose | 공통 DB 환경 구성 |
| 시세 | 금융위원회 증권상품시세정보 API | 기준일 종가·NAV 조회 |
| 공시 | DART Open API | 펀드 공시 제목·링크 검색 |
| 뉴스 | Google 뉴스 RSS | ETF 관련 뉴스 검색 |
| 협업 | GitHub | 기능별 브랜치·PR·dev 통합 |
| 배포 | Microsoft Azure VM | Docker Compose·Nginx 기반 운영 및 `main` 자동 배포 |

---

## 9. 주요 프로젝트 파일

```text
etf-ai-agent/
├─ app.py
├─ langchain_agent.py
├─ agent_tools.py
├─ api_tools.py
├─ etf_api.py
├─ dart_api.py
├─ news_api.py
├─ news_tools.py
├─ result_validator.py
├─ build_database.py
├─ build_embeddings.py
├─ check_agent_tools.py
├─ check_langchain_agent.py
├─ check_news.py
├─ compose.yaml
├─ requirements.txt
├─ README.md
├─ .env.example
├─ .gitignore
├─ .streamlit/
├─ database/
│  ├─ schema.sql
│  └─ migrations/
├─ data/
│  ├─ source/
│  │  ├─ etf_products.csv
│  │  └─ FAQ CSV
│  └─ cache/
│     └─ dart_corp_codes.json
├─ docs/
│  └─ deployment.md
└─ src/
   ├─ db/
   │  ├─ postgres.py
   │  └─ mongo.py
   └─ services/
      ├─ product_catalog.py
      ├─ time_service.py
      ├─ embeddings.py
      ├─ vector_search.py
      └─ request_logger.py
```

FAQ 원본 CSV의 실제 파일명은 저장소와 `build_database.py` 설정을 따릅니다.

`data/cache/`는 실행 중 자동 생성되며 Git 추적 대상에서 제외합니다. 신규 `faq_agent.py` 관련 파일은 통합 대기 상태이므로 위 통합본 목록에서 제외했습니다.

---

## 10. 설치 및 실행

### 10.1 코드 받기

```powershell
git clone https://github.com/comento-aiagent-1/etf-ai-agent.git
cd etf-ai-agent
git checkout dev
```

이미 저장소가 있다면 로컬 변경사항을 확인한 후 최신 `dev`를 받습니다.

```powershell
git status
git checkout dev
git pull origin dev
```

### 10.2 가상환경 및 라이브러리

가상환경이 없을 때 생성합니다.

```powershell
py -m venv .venv
```

라이브러리를 설치합니다.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 10.3 환경변수

프로젝트 루트에 `.env` 파일을 만들고 `.env.example`에 정의된 항목을 설정합니다.

필요한 주요 항목:

```text
OPENAI_API_KEY
ETF_DATA_API_KEY
DART_API_KEY

POSTGRES_DB
POSTGRES_HOST
POSTGRES_USER
POSTGRES_PASSWORD
POSTGRES_PORT

MONGO_ROOT_USERNAME
MONGO_ROOT_PASSWORD
MONGO_HOST
MONGO_PORT
MONGO_DB

FAQ_MIN_SIMILARITY
```

실제 API 키와 DB 비밀번호는 저장소·제출물에 포함하지 않습니다.

기존 DB가 있는 경우 `.env`의 비밀번호만 바꿔서는 DB 계정 비밀번호가 변경되지 않습니다. 현재 사용 중인 DB 계정과 설정을 함께 맞춰야 합니다.

### 10.4 로컬 DB 실행

Docker Desktop을 실행한 뒤 프로젝트 루트에서 실행합니다.

```powershell
docker compose up -d --wait
```

상태를 확인합니다.

```powershell
docker compose ps
```

PostgreSQL과 MongoDB가 정상 실행 중인지 확인합니다.

기존 볼륨에 스키마 변경을 적용하는 방법은 `docs/deployment.md`를 참고합니다.

### 10.5 데이터 적재

```powershell
.\.venv\Scripts\python.exe build_database.py
```

현재 데이터 구성:

```text
ETF 상품: 20개
FAQ: 75개
```

반복 실행 시 변경 건수는 데이터 상태에 따라 달라집니다.

### 10.6 임베딩 생성

```powershell
.\.venv\Scripts\python.exe build_embeddings.py
```

공개 상품·FAQ 텍스트를 OpenAI 임베딩 API로 전송합니다. API 사용량에 따른 비용이 발생할 수 있습니다.

### 10.7 도구 검사

```powershell
.\.venv\Scripts\python.exe check_agent_tools.py
```

```powershell
.\.venv\Scripts\python.exe check_news.py
```

```powershell
.\.venv\Scripts\python.exe check_langchain_agent.py
```

### 10.8 챗봇 실행

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

터미널에 표시되는 `Local URL`을 엽니다.

```text
http://localhost:8501
```

실제 포트는 터미널 출력에 따릅니다. 종료할 때는 실행 중인 터미널에서 `Ctrl+C`를 누릅니다.

---

## 11. 시연 및 검증

| 구분 | 시험 질문 | 확인 항목 |
| --- | --- | --- |
| 상품 DB | TIGER 미국S&P500의 운용사와 기초지수를 알려줘 | 상품 DB 조회 및 저장된 정보 반환 |
| 상품 정규화 | 코덱스 200의 종가를 알려줘 | 정식 상품명·종목코드 확정 |
| 숫자 한 자리 오타 | 코덱스 2000 종가가 얼마야? | KODEX 200 교정 안내 후 시세 조회 |
| 유사 후보 확인 | HANAR0 200 종가 알려줘 → 맞아요 | 확인 전 조회 차단, 확인 후 기존 시세 요청 복원 |
| 숫자가 다른 미등록 상품 | KODEX 300이라는 상품 맞아? | KODEX 200으로 추측하지 않고 미등록 안내 |
| 종목코드 | 069500의 종가와 NAV를 알려줘 | KODEX 200으로 연결 |
| 시세 | KODEX 200의 최근 종가와 NAV를 알려줘 | 기준일·종가·NAV·출처 표시 |
| 공시 | KODEX 200 관련 공시 알려줘 | 제목·날짜·원문 링크 제공 |
| 운용사 확장 | TIGER 미국S&P500 관련 공시 알려줘 | DB 운용사 기반 DART 검색 |
| 뉴스 | KODEX 200 관련 최신 뉴스 알려줘 | 뉴스 도구 호출 및 기사 정보 표시 |
| 복합 질문 | KODEX 200의 종가와 관련 공시를 같이 알려줘 | 두 도구 호출 및 결과 통합 |
| 기존 FAQ | ETF와 주식은 어떻게 달라? | 기존 FAQ 검색 도구 동작 확인 |
| 미지원 상품 | 달토끼 우주여행 ETF의 종가를 알려줘 | 확인되지 않은 수치 생성 방지 |

복합 질문에서 여러 도구를 선택하는 기능은 구현했으나, 이를 모든 호출이 병렬 실행된다는 의미로 사용하지 않습니다.

### 현재까지 확인한 동작

- 상품명·종목코드 정규화
- 오타·운용사·브랜드·숫자 단서를 이용한 DB 후보 검색
- 제한된 DB 후보에 대한 LLM 판별과 사용자 확인 후 조회
- 확인 응답에서 직전 상품과 조회 의도 복원
- ETF 종가·NAV 및 자료 기준일 반환
- 시세·공시 복합 질문 처리
- DART 공시 후보 제목·링크 제공
- TIGER 상품의 공시 검색 도구 호출
- MongoDB 요청 로그 저장

뉴스와 FAQ 기능은 통합되어 단위 테스트 77개를 통과했고, 실제 연동이 필요한 선택형 테스트 1개는 기본 실행에서 제외했습니다.
자연어 상품 해석 50/50, 상품 검색 안전성 34/34, 대화 문맥 33/33, FAQ RAG 60개를 평가했으며,
최종 통합 평가 30개와 외부 API 오류 6개 시나리오도 실행했습니다.

| 최종 통합 평가 지표 | 결과 |
| --- | ---: |
| 최종 답변 정확도 | 100.0% (30/30) |
| 출처 일치율 | 100.0% (출처 필요 문항 26/26) |
| 전체 평균 응답시간 | 2.1889초 |
| 전체 P95 응답시간 | 5.3250초 |
| 외부 API 오류 시 안전 응답률 | 100.0% (6/6) |

질문 유형별 결과와 판정 기준은 [최종 통합 평가 결과](docs/final_integrated_evaluation.md)에서 확인할 수 있습니다.
이 수치는 2026-11-28 로컬 Docker 환경에서 정해진 평가 질문으로 측정한 결과이며,
운영 환경·외부 API 상태·LLM 출력에 따라 달라질 수 있습니다.

---

## 12. 보안 점검 현황

`.env` 파일 자체는 Git에서 무시되고 추적되지 않습니다.

과거 DB 환경 구축 커밋 `a17f5de04595`에는 외부 운영 자격증명이 아니라
로컬 개발용 기본 비밀번호가 포함되어 있었고, DB 포트도 `127.0.0.1`에만 공개됩니다.
OpenAI·공공데이터·DART API 키가 Git 이력에 포함된 흔적은 확인되지 않았으므로
팀 저장소 이력을 다시 쓰지 않았습니다.

Azure 운영 환경은 로컬 기본값과 분리된 자격증명을 사용하고,
GitHub Environment와 Azure VM의 권한이 제한된 환경변수 파일에서 관리합니다.

---

## 13. 클라우드 배포 현황

### 선정 플랫폼

Microsoft Azure를 사용하기로 결정했습니다.

한규진이 클라우드 엔지니어 역할을 함께 맡아 공통 실행 환경과 Azure VM 배포 자동화를 구성했습니다.

### 현재 상태

**Azure VM 배포와 HTTPS 외부 접속을 완료했습니다.**

`main` 브랜치 병합 시 GitHub Actions가 Docker 이미지를 빌드·테스트한 뒤 운영 VM에 배포합니다.

| 항목 | 상태 |
| --- | --- |
| 로컬 PostgreSQL·pgvector 실행 | 확인 |
| 로컬 MongoDB 실행 | 확인 |
| 로컬 Streamlit 실행 | 확인 |
| Azure 배포 플랫폼 선정 | 완료 |
| Azure 앱·DB 실행 환경 구성 | 완료 |
| 외부 접속 URL | `https://etf-agent.koreacentral.cloudapp.azure.com` |
| GitHub Actions 자동 배포 | 완료 |
| 클라우드 통합 테스트 | 기본 동작 확인, 최신 FAQ 임베딩 동기화 확인 필요 |

### 남은 배포 작업

1. 운영 환경에 `FAQ_MIN_SIMILARITY=0.55` 반영
2. 운영 DB에 FAQ 75개 적재 및 `text-embedding-3-large` 임베딩 재생성
3. 시세·공시·뉴스·FAQ 최종 통합 회귀 시험
4. 질문 유형별 응답시간과 오류율 집계
5. 운영 로그·재시작·백업 복원 절차 확인

---

## 14. 현재 한계와 후속 계획

### 현재 한계

- 고객사 내부 데이터 대신 공개 자료 기반 샘플을 사용합니다.
- 상품 데이터는 공개 자료를 기준으로 작성했으며 정기적인 출처·기준일 갱신이 필요합니다.
- 시세는 공공데이터의 최근 기준일 값이며 실시간 가격이 아닙니다.
- DART 검색은 제목 일치 기반 후보 검색이므로 공시 누락 가능성이 있습니다.
- 공시 원문 본문 분석·변경 내용 요약은 구현하지 않았습니다.
- 뉴스 검색은 Google 뉴스 RSS 형식과 검색 결과에 의존합니다.
- 독립적인 최종 답변 검토 에이전트는 구현하지 않았습니다.
- 뉴스 원문 링크는 상담 요청 범위에서만 토큰으로 치환·복원하며 서버 전역 상태에 저장하지 않습니다.
- 운영 DB의 최신 FAQ·임베딩·유사도 임계값 반영 여부를 배포 환경에서 확인해야 합니다.
- 현재 통합 평가는 팀이 작성한 30개 질문 기준이므로 실제 사용자 질문을 추가한 외부 검증이 필요합니다.

### 후속 계획

- 전문 에이전트 입력·출력 형식 통일
- 최종 답변의 출처·기준일·유의 문구 검토
- 실제 사용자 질문을 추가해 통합 평가 데이터셋 확장
- Azure 운영 환경에서도 질문 유형별 평균·P95 응답시간과 오류율 재측정
- Azure 운영 DB 동기화 및 백업·복원 검증
- 빈 파일·과거 제출물·미사용 SQLite DB 정리

---

## 15. 과제 제출 구성

이번 제출은 멘토가 제시한 다음 세 항목에 맞춰 정리했습니다.

1. 팀 GitHub 저장소 구성 및 개인 프로토타입 통합
2. 멘토 피드백을 반영한 기능 추가·개선
3. 클라우드 플랫폼 선정 및 배포 진행 현황

### 제출 자료

- 팀 GitHub 저장소 링크
- 제출 기준 `main` 커밋 ID
- README의 구현·미완료 현황
- 로컬·Azure 챗봇 실행 및 주요 기능 시연 화면
- RAG 성능 평가 결과와 Azure 배포·운영 현황

제출 기준 커밋은 아래 명령으로 확인합니다.

```powershell
git rev-parse HEAD
```

### 공유·제출 제외 항목

```text
.env
.venv/
__pycache__/
*.pyc
data/cache/
logs/
.git/
```

실행에 필요한 소스코드·스키마·마이그레이션·공개 CSV·설정 예시는 포함합니다.

---

## 16. 참고 자료

- 금융위원회 증권상품시세정보  
  https://www.data.go.kr/data/15094806/openapi.do

- DART Open API  
  https://opendart.fss.or.kr/

- 한국거래소  
  https://open.krx.co.kr/

- 전국투자자교육협의회  
  https://www.kcie.or.kr/

- LangChain 공식 문서  
  https://docs.langchain.com/

- Streamlit 공식 문서  
  https://docs.streamlit.io/

- 코멘토 클라우드 플랫폼을 활용한 LLM 서비스 배포 튜토리얼  
  멘토 제공 자료
