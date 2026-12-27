# Supabase 보안 설정 (개인 매매 일지)

`positions` 테이블을 본인 계정 한 명만 읽고 쓸 수 있도록 설정합니다. 사이트와 데이터베이스는 그대로 유지합니다.

**중요:** 새 로그인 화면만으로는 예전 익명 API 접근이 차단되지 않습니다. 아래 DB 설정까지 완료해야 합니다. 기존 테이블의 접근 정책에 따라 설정 전에는 외부인이 기록에 접근할 수 있으므로 즉시 점검하세요.

1. 매매 일지의 **데이터 → JSON 다운로드**로 기존 기록을 별도 백업합니다. Supabase 대시보드에서도 필요한 백업을 합니다. JSON 백업에는 개인 투자 기록이 있으므로 GitHub에 올리지 않습니다.
2. [Supabase Dashboard](https://supabase.com/dashboard)에서 기존 프로젝트를 엽니다.
3. **Authentication → Users → Add user**에서 본인 이메일과 고유한 강력한 비밀번호로 사용자를 만듭니다. 이메일 확인이 완료되도록 설정합니다. 이미 본인 전용 계정이 있다면 그 계정을 사용합니다. 해당 사용자의 **User UID**(UUID)를 복사합니다.
4. Authentication 설정에서 신규 사용자 가입(Allow new users to sign up)을 끕니다. 이메일/비밀번호 로그인은 계속 허용합니다.
5. **SQL Editor → New query**에 [SUPABASE_SECURITY.sql](SUPABASE_SECURITY.sql) 전체 내용을 붙여 넣습니다. 0으로 구성된 예시 UUID를 3단계의 본인 User UID로 바꾸고 Run을 누릅니다. UUID를 공개 저장소에 커밋하지 않습니다. 이 스크립트는 `public.positions`의 기존 정책을 교체하지만 기존 레코드를 수정 또는 삭제하지 않습니다.
6. 결과에서 `rls_enabled`가 true, 정책이 `Only journal owner` 한 개, 네 가지 anonymous 권한이 모두 false인지 확인합니다. 공개 뷰나 SECURITY DEFINER 함수, service_role 키 공개 여부 등 별도 접근 경로도 프로젝트에서 확인합니다.
7. [매매 일지](https://zieuns.github.io/trading-journal/)에 접속하고 강력 새로고침(⌘⇧R) 후 우측 상단 **로그인**을 누릅니다. 3단계의 이메일과 비밀번호를 입력합니다. 일치하는 본인 기록을 확인합니다. 브라우저와 DB 기록이 다르면 확인 후 병합합니다. 충돌이 있으면 자동 업로드를 멈춥니다.
8. 로그아웃 후 시크릿 창으로 접근해 클라우드 기록이 표시되지 않는지 확인합니다. 기존 브라우저에는 오프라인용 로컬 사본이 유지되므로 공유 컴퓨터에서는 사용하지 않습니다.

로그인하기 전에는 브라우저에서 기록을 관리할 수 있지만 클라우드 동기화는 이루어지지 않습니다. 오프라인에서 삭제한 기록은 DB에 남아 다시 나타날 수 있으니 클라우드 삭제는 로그인 및 동기화가 완료된 상태에서 진행합니다.

공개용 anon 키는 클라이언트에서 사용하도록 설계된 키이며, 올바른 RLS와 권한 제한이 있어야 안전합니다. service_role 키, DB 비밀번호, 토스 Client Secret은 공개하지 않습니다.

공식 문서: [Row Level Security](https://supabase.com/docs/guides/database/postgres/row-level-security), [API keys](https://supabase.com/docs/guides/api/api-keys), [Password-based Auth](https://supabase.com/docs/guides/auth/passwords).
