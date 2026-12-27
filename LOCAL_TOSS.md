# Trading Journal · 맥북 토스 API 연동

기존 GitHub Pages 주소와 Supabase 투자 기록을 그대로 사용합니다. 토스증권에서 시세만 받아오는 로컬 서버는 맥북의 루프백 주소에만 연결됩니다.

## 처음 한 번

1. 토스증권 WTS의 Open API 설정에서 이 맥북이 접속하는 인터넷 회선의 **공인 IP**를 허용 IP로 등록했는지 확인합니다.
2. 맥북 터미널에서 이 저장소를 내려받은 폴더로 이동한 다음 아래 명령을 실행합니다. Python 3.9 이상과 tkinter가 필요합니다. Python의 기본 SSL 인증서가 비어 있으면 certifi에 포함된 인증서 묶음을 사용합니다. 둘 다 없다면 macOS용 Python의 Install Certificates.command를 실행하세요.

   ```bash
   python3 local_toss_server.py
   ```

3. 맥OS 입력창 두 개가 차례로 나타납니다. 발급받은 Client ID와 Client Secret을 복사한 뒤 각 입력창의 **붙여넣기** 버튼과 확인을 차례로 누릅니다. Secret은 숨겨지고 토스 인증과 시세 조회가 성공한 뒤에만 맥북의 개인 설정 파일(파일 권한 600)에 저장됩니다. GitHub나 브라우저에 업로드하지 마세요.
4. 터미널을 켜둔 상태로 [Trading Journal](https://zieuns.github.io/trading-journal/)을 Chrome에서 열고 **토스 연결**을 누릅니다.
5. 브라우저가 로컬 네트워크 접근을 요청하면 허용합니다. '토스 연결됨'을 확인합니다.

## 이후 사용

서버를 다시 켜려면 같은 명령을 실행합니다. 서버 종료는 터미널에서 Ctrl+C를 누르면 됩니다. API 키를 다시 입력하려면:

```bash
python3 local_toss_server.py --configure
```

키를 삭제할 때는 `~/.config/trading-journal/toss.json` 파일을 삭제합니다. 키가 폐기되거나 인터넷 회선의 IP가 바뀌면 토스 API 설정도 확인하세요.

## 범위

- 토스 공식 Open API: 미국 및 한국(코스피·코스닥) 주식·ETF 검색, 현재가, 일봉 조회. 미국은 USD 및 SPY·QQQ 비교, 한국은 KRW 및 KODEX 200·KODEX 코스닥150 ETF 비교.
- Finnhub: 미국 주식 재무지표 및 동종업계 비교. 한국 종목 재무지표는 수동 입력.
- 기존 투자 기록은 유지하며, Supabase 동기화에는 본인 로그인이 필요합니다. [보안 설정 안내](SUPABASE_SECURITY.md)를 반드시 완료하세요.
- 차트는 토스의 수정주가 일봉을 사용하며, 실시간성 현재가는 별도로 조회합니다. 실시간성이 보장되지 않는 장외 시간 데이터나 단순 최신 일봉은 주문 가격으로 해석하지 마세요.
- 주문, 계좌 조회, 출금 등의 기능은 구현하지 않았습니다. 토스 시세는 본인 용도로만 사용하세요.

토스의 공식 [인증](https://developers.tossinvest.com/docs/auth), [시세](https://developers.tossinvest.com/docs/market-data), [종목 정보](https://developers.tossinvest.com/docs/stock-info) 문서를 참고했습니다.

## 맥 로그인 시 자동 실행

처음 한 번 기존 터미널 서버를 Control+C로 종료하고 다음 명령을 실행합니다.

```bash
python3 install_toss_autostart.py
```

LaunchAgent가 개인 Library 폴더에 등록되며, 서버 파일은 Application Support에 복사됩니다. 로그인 후 서버가 자동 실행되고 터미널을 닫아도 유지됩니다. 정상 인증된 기존 키를 사용하며 백그라운드에서는 키 입력창을 띄우지 않습니다. 현재 IP가 바뀌면 토스 설정에서 새로운 공인 IP를 허용해야 합니다.

상태 확인: `python3 install_toss_autostart.py --status`

자동 시작 해제: `python3 install_toss_autostart.py --uninstall`

서버 코드를 갱신할 때 설치 명령을 다시 실행하면 새 버전으로 교체합니다. 기존 토스 인증 파일 및 투자 기록은 삭제하지 않습니다.
