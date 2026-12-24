// Keep source strings so switching languages never rebuilds an open dialog.
(() => {
 const languages=["vi","en","es","zh-Hans","ja"];
 const labels=[
  ["TRACE không giao dịch bằng tiền thật.", "TRACE does not trade with real money.", "TRACE no opera con dinero real.", "TRACE 不使用真实资金交易。", "TRACE は実資金で取引しません。"],
  ["Quyền Demo vẫn gắn với tài khoản đã duyệt.", "Demo permissions stay with the approved account.", "Los permisos Demo siguen vinculados a la cuenta aprobada.", "模拟交易权限仍绑定到已批准的账户。", "デモ権限は承認済み口座にのみ適用されます。"],
  ["Giao dịch Demo cần Exness USD và XAUUSD.", "Demo trading requires an Exness USD account and XAUUSD.", "El modo Demo requiere una cuenta Exness en USD y XAUUSD.", "模拟交易需要 Exness 美元账户和 XAUUSD。", "デモ取引には Exness 米ドル口座と XAUUSD が必要です。"],
  ["MT5 đã kết nối ở chế độ chỉ đọc.", "MT5 connected in read-only mode.", "MT5 conectado en modo de solo lectura.", "MT5 已连接，只读模式。", "MT5 に読み取り専用で接続しました。"],
  ["Máy chủ", "Server", "Servidor", "服务器", "サーバー"],
  ["Tài khoản rút gọn", "Account alias", "Alias de la cuenta", "账户别名", "口座の別名"],
  ["Tiền tệ", "Currency", "Divisa", "货币", "通貨"],
  ["Cập nhật", "Updated", "Actualización", "更新时间", "更新日時"],
  ["Chọn đúng XAUUSD trong Market Watch.", "Select XAUUSD in Market Watch.", "Selecciona XAUUSD en Observación del Mercado.", "请在市场报价中选择 XAUUSD。", "気配値表示で XAUUSD を選択してください。"],
  ["MT5 chưa tính được chỉ báo.", "Waiting for MT5 indicators.", "Esperando indicadores de MT5.", "正在等待 MT5 指标。", "MT5 の指標を待っています。"],
  ["Chưa có giá hai chiều.", "Waiting for bid and ask prices.", "Esperando precios de compra y venta.", "等待买卖报价。", "売値・買値を待っています。"],
  ["Ngoài TRACE","Outside TRACE","Fuera de TRACE","TRACE 以外","TRACE 管理外"],
  ["Vị thế","Positions","Posiciones","持仓","ポジション"],
  ["Lệnh chờ","Pending orders","Órdenes pendientes","挂单","待機注文"],
  ["Trên Trial14 hedging, TRACE chỉ quản lý lệnh của mình. Giới hạn vốn vẫn tính trên cả tài khoản Demo.","On Trial14 hedging, TRACE manages only its own trades. Equity limits apply to the entire Demo account.","En Trial14 con cobertura, TRACE solo gestiona sus operaciones. Los límites de capital se aplican a toda la cuenta Demo.","在 Trial14 对冲模式下，TRACE 仅管理自己的交易。资金限制适用于整个模拟账户。","Trial14 のヘッジ口座では TRACE は自分の取引だけを管理します。資金制限はデモ口座全体に適用されます。"],
  ["Chưa xác minh được quyền quản lý lệnh. TRACE đang đối chiếu với MT5.","Order ownership is uncertain. TRACE is checking with MT5.","Titularidad de orden sin confirmar. TRACE está verificando con MT5.","订单归属尚未确认。TRACE 正在与 MT5 核对。","注文の所有者を MT5 と照合しています。"],
  ["Đã xác minh lệnh TRACE đóng bằng SL/TP. Chỉ xét tín hiệu mới.","TRACE exit verified at SL/TP. Only new signals will be evaluated.","Cierre por SL/TP confirmado. Solo se evaluarán señales nuevas.","已确认 TRACE 止损或止盈平仓。仅评估新信号。","TRACE の SL/TP 決済を確認しました。新しいシグナルのみ評価します。"],
  ["MT5 từng mất kết nối khi có vị thế. Giữ bảo vệ và chờ vị thế đóng để đối chiếu.","MT5 disconnected with a position open. Keep protection in place and reconcile after it closes.","Se perdió la conexión con una posición abierta. Se mantiene la protección hasta conciliar el cierre.","MT5 在持仓时断线。保留保护，平仓后核对。","保有中に MT5 が切断されました。保護を維持し、決済後に照合します。"],
  ["Đã đóng vị thế. Chờ nến M1 cuối cùng đóng để đối chiếu tick.","Position closed. Waiting for the last M1 bar to close to check ticks.","Posición cerrada. Se espera el cierre de la última vela M1 para verificar los ticks.","已平仓。等待最后一根 M1 K 线收盘后核对报价。","決済済みです。最後の M1 足の確定後にティックを照合します。"],
  ["Đã đóng vị thế. Đang đọc bù tick và đối chiếu nến M1 với MT5.","Position closed. Fetching missing ticks and checking M1 bars against MT5.","Posición cerrada. Se recuperan ticks y se verifican las velas M1 con MT5.","已平仓。正在补齐报价并与 MT5 核对 M1 K 线。","決済済みです。欠落ティックを取得し、MT5 の M1 足と照合中です。"],
  ["Chờ đối chiếu đúng phiên MT5, lịch sử khớp và dữ liệu giá sau gián đoạn.","Waiting to verify the MT5 session, fills and price history after a disconnect.","Se espera verificar la sesión de MT5, las ejecuciones y los precios tras la desconexión.","断线后等待核对 MT5 会话、成交和历史报价。","切断後の MT5 セッション、約定と価格履歴の確認待ちです。"],
  ["Chờ MT5 nạp TraceGuard 23.17 để xác nhận sau gián đoạn.","Reload TraceGuard 23.17 in MT5 to reconcile the interruption.","Vuelve a cargar TraceGuard 23.17 en MT5 para verificar la interrupción.","请在 MT5 中重新加载 TraceGuard 23.17 以核对中断情况。","切断を照合するために MT5 で TraceGuard 23.17 を再読み込みしてください。"],
  ["Đã đối chiếu lịch sử. Chờ báo giá mới và TraceGuard xác nhận.","History verified. Waiting for new quotes and TraceGuard confirmation.","Historial verificado. Se esperan precios nuevos y confirmación de TraceGuard.","历史已核对。正在等待新报价和 TraceGuard 确认。","履歴を照合しました。新しい価格と TraceGuard の確認を待機中です。"],
  ["Đã đối chiếu gián đoạn MT5. Chỉ xét tín hiệu mới.","MT5 interruption reconciled. Only new signals will be evaluated.","Interrupción de MT5 conciliada. Solo se evaluarán señales nuevas.","已核对 MT5 中断。仅评估新信号。","MT5 の切断を照合しました。新しいシグナルのみ評価します。"],
  ["Chưa loại trừ khả năng chạm giới hạn vốn trong lúc mất kết nối. Giữ khóa.","A capital limit may have been reached while disconnected. New positions remain blocked.","Es posible que se haya alcanzado el límite de capital. Se mantiene el bloqueo.","断线期间可能触及资金限制。继续禁止开新仓。","切断中に資金上限に達した可能性があるため、新規建玉を制限します。"],
  ["Đang tạm dừng theo yêu cầu. Chưa đối chiếu gián đoạn MT5.","Paused by user. MT5 interruption pending review.","Pausado por el usuario. Interrupción de MT5 pendiente de revisión.","用户已暂停。MT5 中断待核对。","ユーザーが一時停止しました。MT5 切断は確認待ちです。"],
  ["Đã đối chiếu lệnh. Chủ dự án cho phép riêng lần thiếu tick này.","Trade reconciled. The owner approved this missing tick only.","Operación conciliada. El propietario autorizó solo este tick ausente.","交易已核对。所有者仅批准了本次缺失的报价。","取引照合済み。今回の欠落ティックのみ承認されました。"],
  ["Đã đối chiếu tick và lịch sử khớp với MT5.","Ticks and fills verified against MT5.","Ticks y ejecuciones verificados con MT5.","已与 MT5 核对报价和成交历史。","ティックと約定履歴を MT5 と照合しました。"],
  ["Chờ giá","Awaiting price","Sin precio","等待价格","価格待ち"],
  ["Chờ kết nối","Waiting for connection","Esperando conexión","等待连接","接続待ち"],
  ["Chờ dữ liệu từ MT5","Waiting for MT5 data","Esperando datos de MT5","等待 MT5 数据","MT5 データ待ち"],
  ["Trong MT5, mở Navigator → Services → TraceReader → Add Service rồi chọn Start nếu bộ đọc chưa chạy.","In MT5, open Navigator → Services → TraceReader → Add Service. Select Start if the reader is inactive.","En MT5, abre Navigator → Services → TraceReader → Add Service. Pulsa Start si el lector está inactivo.","在 MT5 中打开 Navigator → Services → TraceReader → Add Service。若未运行，请选择 Start。","MT5 で Navigator → Services → TraceReader → Add Service を開き、停止中なら Start を選択します。"],
  ["Chờ dữ liệu tick MT5","Waiting for MT5 ticks","Esperando ticks de MT5","等待 MT5 报价","MT5 ティック待ち"],
  ["AI chính chỉ xét tín hiệu và kết quả lệnh.","The primary AI reviews signals and trade outcomes only.","La IA principal solo evalúa señales y resultados.","主 AI 仅评估信号和交易结果。","メイン AI はシグナルと取引結果のみを評価します。"],
  ["Đã mở TRACE trên Mac.","TRACE started on this Mac.","Se abrió TRACE en este Mac.","已在 Mac 上打开 TRACE。","Mac で TRACE を起動しました。"],
  ["Đã cập nhật chế độ hoạt động.","Operating mode updated.","Modo actualizado.","运行模式已更新。","動作モードを更新しました。"],
  ["Đang kiểm tra","Checking","Comprobando","检查中","確認中"],
  ["Đang kiểm tra…","Checking…","Comprobando…","检查中…","確認中…"],
  ["Mức sử dụng","Usage","Uso","用量","使用量"],
  ["Hỏi về một quyết định hoặc giao cho AI kiểm chứng một ý tưởng trên dữ liệu vàng.","Ask about a decision or have AI test an idea against gold price data.","Pregunta por una decisión o prueba una idea con precios del oro.","询问决策或让 AI 用黄金价格数据验证想法。","判断の理由を尋ねるか、金価格データでの検証を AI に依頼します。"],
  ["AI đang nghiên cứu điều gì?","What is AI researching?","¿Qué investiga la IA?","AI 正在研究什么？","AI の研究内容は？"],
  ["So sánh hai cách quản lý vị thế","Compare two ways to manage a position","Comparar dos formas de gestionar una posición","比较两种持仓管理方式","2 つの建玉管理方法を比較"],
  ["Tìm dấu hiệu đảo chiều sau biến động lớn","Look for reversals after large price moves","Buscar giros tras grandes movimientos","寻找大幅波动后的反转信号","大きな変動後の反転を探す"],
  ["Chọn mô hình AI","Choose an AI model","Elegir modelo de IA","选择 AI 模型","AI モデルの選択"],
  ["Máy Mac","On Mac","En Mac","本地 Mac","この Mac"],
  ["Đăng nhập","Sign in","Iniciar sesión","登录","ログイン"],
  ["Khóa API","API key","Clave API","API 密钥","API キー"],
  ["Đang chọn","Selected","Seleccionado","当前选择","選択中"],
  ["Ollama hỗ trợ","Ollama assistant","Asistente Ollama","Ollama 助手","Ollama アシスタント"],
  ["ĐANG TẮT","OFF","INACTIVO","已关闭","無効"],
  ["Đang tắt.","Off.","Desactivado.","已关闭。","無効です。"],
  ["Qwen nghiên cứu trên Mac khi rảnh. Nếu anh duyệt kế hoạch trước, Qwen có thể phản biện độc lập. Lập kế hoạch dự phòng cần quyền riêng. Tắt hỗ trợ sẽ chuyển nhiệm vụ tiếp theo cho AI chính và có thể tính phí.","Qwen runs research when your Mac is idle and can review preapproved plans independently. Backup planning needs separate permission. Turning this off sends the next task to the main AI and may incur charges.","Qwen investiga en el Mac cuando está libre y puede revisar planes aprobados. La planificación de reserva requiere permiso. Desactivar esta opción puede generar cargos de la IA principal.","Qwen 在 Mac 空闲时研究，可独立复核已批准的计划。备用计划需单独授权。关闭后下一项任务由主 AI 处理，可能产生费用。","Qwen は Mac の空き時間に研究し、承認済み計画を検証します。予備計画には別の許可が必要です。無効にすると次のタスクはメイン AI に送られ、料金が発生する場合があります。"],
  ["Trên máy Mac","On this Mac","En este Mac","此 Mac 上","この Mac 上"],
  ["Làm mới","Refresh","Actualizar","刷新","更新"],
  ["Đang đọc danh sách Ollama…","Loading Ollama models…","Cargando modelos de Ollama…","加载 Ollama 模型…","Ollama モデルを読み込み中…"],
  ["Dung lượng tệp model trên máy. TRACE chỉ dùng model tạo văn bản cục bộ, không tải thêm. Khi đổi model, tạm dừng mở lệnh và duyệt lại khung Demo cho model mới.","Sizes refer to local files. TRACE uses installed text models only. Pause new entries before switching, then reapprove Demo timeframes for the new model.","Se muestran tamaños locales. TRACE solo usa modelos de texto instalados. Pausa las entradas antes de cambiar y vuelve a aprobar los periodos demo.","显示本地文件大小。TRACE 仅使用已安装的文本模型。切换前请暂停开仓，再为新模型重新批准模拟交易周期。","サイズはローカルファイルの容量です。インストール済みのテキストモデルのみ使用します。切り替える前に新規注文を停止し、デモ時間足を再承認してください。"],
  ["Mức suy luận","Reasoning effort","Razonamiento","推理强度","推論の強さ"],
  ["Mặc định của mô hình","Model default","Predeterminado","模型默认值","モデルの既定値"],
  ["Mô hình","Model","Modelo","模型","モデル"],
  ["Thấp","Low","Bajo","低","低"],
  ["Cao","High","Alto","高","高"],
  ["Trung bình","Medium","Medio","中","中"],
  ["Chưa có danh sách mức suy luận cho mô hình này. TRACE dùng mặc định của nhà cung cấp.","No reasoning levels are available. TRACE uses the provider default.","No hay niveles disponibles. Se usa el valor del proveedor.","暂无可用推理级别。使用服务商默认设置。","推論レベルがないため、提供元の既定値を使用します。"],
  ["Mức cao có thể tăng thời gian và token. Thay đổi có hiệu lực sau khi bấm Sử dụng.","Higher levels may take longer and use more tokens. Select Use to apply changes.","Un nivel alto puede consumir más tiempo y tokens. Pulsa Usar para aplicar.","更高级别可能耗时更长、消耗更多令牌。选择使用以应用。","高いレベルでは時間とトークンが増える場合があります。使用を選択して適用します。"],
  ["Thoát hẳn TRACE thì lần sau cần xác nhận lại dịch vụ ngoài. Chỉ chuyển mô hình khi đã hết lượt AI và an toàn để đổi.","Reconfirm external services after quitting TRACE. Wait for active AI requests to finish before switching models.","Vuelve a confirmar los servicios externos al reiniciar TRACE. Espera a que terminen las solicitudes antes de cambiar de modelo.","完全退出 TRACE 后需重新确认外部服务。请等 AI 请求结束后再切换模型。","TRACE 終了後は外部サービスの再確認が必要です。AI の処理完了後にモデルを切り替えてください。"],
  ["Token và chi phí","Tokens and costs","Tokens y costes","令牌与费用","トークンと費用"],
  ["lượt","requests","solicitudes","次请求","件"],
  ["token cục bộ","local tokens","tokens locales","本地令牌","ローカルトークン"],
  ["Đã dừng","Stopped","Detenido","已停止","停止中"],
  ["Chờ vị thế TRACE.","Waiting for a TRACE position.","Esperando posición TRACE.","等待 TRACE 持仓。","TRACE 建玉待ち。"],
  ["Đã dừng AI","AI stopped","IA detenida","AI 已停止","AI 停止中"],
  ["Đang quan sát","Watching","Observando","观察中","監視中"],
  ["Tham chiếu","Reference","Referencia","参考","参考"],
  ["Giá đóng nằm trên EMA 20","Close above EMA 20","Cierre sobre EMA 20","收盘高于 EMA 20","終値は EMA 20 より上"],
  ["Giá đóng nằm dưới EMA 20","Close below EMA 20","Cierre bajo EMA 20","收盘低于 EMA 20","終値は EMA 20 より下"],
  ["Đã theo dõi","Tracked","Registrados","已跟踪","記録済み"],
  ["tick trên Mac","ticks on Mac","ticks en Mac","个本地报价","ティック（Mac）"],
  ["Công thức mới","New formula","Fórmula nueva","新公式","新しい式"],
  ["Không có MA trực tiếp trong công thức","No direct MA in formula","Sin MA directa en la fórmula","公式不直接使用 MA","数式に直接の MA なし"],
  ["Điểm","Score","Puntuación","分数","スコア"],
  ["Ngưỡng","Threshold","Umbral","阈值","閾値"],
  ["Lần xét","Last review","Última revisión","上次评估","前回の確認"],
  ["Chờ nến","Waiting for the next candle on","Esperando la próxima vela de","等待下一根","次の足待ち"],
  ["tiếp theo đóng.","to close.","para cerrar.","收盘。","の確定"],
  ["Đang ghi nhận","Recording","Registrando","记录中","記録中"],
  ["Ngôn ngữ","Language","Idioma","语言","言語"],
  ["Khu vực","Navigation","Navegación","导航","ナビゲーション"],
  ["Hoạt động AI","AI activity","Actividad de IA","AI 动态","AI の状況"],
  ["Giao dịch","Trades","Operaciones","交易","取引"],
  ["Báo cáo","Reports","Informes","报告","レポート"],
  ["Chờ kiểm tra","Pending checks","En revisión","等待检查","確認待ち"],
  ["Dừng khẩn cấp","Emergency stop","Parada urgente","紧急停止","緊急停止"],
  ["Chỉ đọc","Read only","Solo lectura","只读","読み取り専用"],
  ["Mẫu cách ly","Sandbox","Prueba aislada","沙盒","テスト環境"],
  ["Chỉ quan sát","Observe only","Solo observar","仅观察","監視のみ"],
  ["Đang khóa","Locked","Bloqueado","已锁定","ロック中"],
  ["Đang dừng","Paused","En pausa","已暂停","停止中"],
  ["Demo đang bật","Demo on","Demo activa","模拟交易已开启","デモ有効"],
  ["Demo · Xác nhận từng lệnh","Demo · Confirm each order","Demo · Confirmar cada orden","模拟交易 · 逐笔确认","デモ · 注文ごとに確認"],
  ["Điều khiển","Controls","Controles","控制","操作"],
  ["Điều khiển nhanh","Quick controls","Accesos rápidos","快捷控制","クイック操作"],
  ["Cài đặt","Settings","Ajustes","设置","設定"],
  ["Vào lệnh Demo","Demo trading","Operar en demo","模拟交易","デモ取引"],
  ["ĐANG CHẠY","RUNNING","EN CURSO","运行中","実行中"],
  ["ĐANG DỪNG","PAUSED","EN PAUSA","已暂停","停止中"],
  ["ĐANG CHỜ","WAITING","EN ESPERA","等待中","待機中"],
  ["Đang chờ","Waiting","En espera","等待中","待機中"],
  ["Đang giám sát","Monitoring","Supervisión","监控中","監視中"],
  ["MẤT KẾT NỐI","OFFLINE","SIN CONEXIÓN","已断开","切断"],
  ["Bấm để chạy","Click to start","Iniciar","点击启动","クリックで開始"],
  ["Bấm để dừng","Click to stop","Detener","点击停止","クリックで停止"],
  ["Khung","Timeframe","Periodo","周期","時間足"],
  ["Demo bật","Demo on","Demo activa","模拟已开启","デモ有効"],
  ["Demo chờ","Demo waiting","Demo en espera","模拟等待中","デモ待機"],
  ["Chờ duyệt","Pending approval","Por aprobar","等待批准","承認待ち"],
  ["Quan sát","Observe","Observar","观察","監視"],
  ["Lệnh ảo","Paper trades","Simulación","纸上交易","仮想取引"],
  ["AI · Lệnh ảo","AI · Paper trades","IA · Simulación","AI · 纸上交易","AI · 仮想取引"],
  ["Học trực tiếp trên Demo","Learning on Demo","Aprendizaje en demo","模拟账户学习","デモで学習中"],
  ["AI vẫn phân tích tín hiệu, nghiên cứu công thức và học từ lệnh ảo. Không mở lệnh MT5 Demo trên khung này.","AI studies signals and strategies and learns from paper trades. No MT5 Demo entries on this timeframe.","La IA estudia señales y estrategias y aprende de operaciones simuladas. Sin entradas en MT5 Demo en este periodo.","AI 继续研究信号与策略，从纸上交易中学习。此周期不在 MT5 模拟账户开仓。","AI はシグナルと戦略を研究し、仮想取引から学習します。この時間足では MT5 デモに発注しません。"],
  ["Đang bảo vệ vị thế Demo","Protecting Demo position","Protegiendo posición demo","正在保护模拟持仓","デモ建玉を保護中"],
  ["Đã dừng mở lệnh Demo","Demo entries paused","Entradas en pausa","模拟开仓已暂停","デモ新規注文を停止中"],
  ["AI đang phân tích tín hiệu","AI is reviewing a signal","Analizando señal","AI 正在分析信号","AI がシグナルを分析中"],
  ["Đang chờ MT5 xác nhận","Awaiting MT5 confirmation","Esperando a MT5","等待 MT5 确认","MT5 の確認待ち"],
  ["Đang kết nối lại MT5","Reconnecting to MT5","Reconectando con MT5","正在重连 MT5","MT5 に再接続中"],
  ["Đang đối chiếu lại phiên Demo","Verifying Demo session","Verificando sesión demo","核对模拟会话","デモセッションを確認中"],
  ["Đang khóa mở vị thế mới","New positions blocked","Nuevas posiciones bloqueadas","已禁止开新仓","新規建玉を制限中"],
  ["Khóa mở mới","Entries locked","Entradas bloqueadas","禁止开仓","新規注文禁止"],
  ["Điểm dưới mức kích hoạt.","Signal below threshold.","Señal por debajo del umbral.","信号低于阈值。","シグナルは閾値未満です。"],
  ["Xem tình trạng","View status","Ver estado","查看状态","状態を表示"],
  ["Điều tra sự cố","Investigate","Investigar","排查问题","問題を調査"],
  ["Hướng dẫn kết nối","Connection guide","Guía de conexión","连接指南","接続ガイド"],
  ["Chọn khung Demo","Demo timeframes","Periodos demo","选择模拟周期","デモ時間足"],
  ["Duyệt lại khung Demo","Review Demo timeframes","Revisar periodos demo","复核模拟周期","デモ時間足を再確認"],
  ["Phê duyệt Demo","Demo approval","Aprobación de demo","模拟交易授权","デモ承認"],
  ["Chọn cả 5 khung","Select all 5","Seleccionar los 5","全选 5 个周期","5 つすべて選択"],
  ["Đã kết nối","Connected","Conectado","已连接","接続済み"],
  ["Sẵn sàng","Ready","Listo","就绪","準備完了"],
  ["Chưa có tín hiệu","No signal","Sin señal","暂无信号","信号なし"],
  ["Chờ giá mới","Awaiting quote","Esperando precio","等待报价","レート待ち"],
  ["Đang bật","Enabled","Activo","已启用","有効"],
  ["ĐANG BẬT","ON","ACTIVO","已启用","有効"],
  ["Chưa bật","Disabled","Inactivo","未启用","無効"],
  ["Trò chuyện với AI","Chat with AI","Chat con IA","与 AI 聊天","AI チャット"],
  ["Ngữ cảnh theo luồng","Context by task","Contexto por tarea","各任务上下文","タスク別コンテキスト"],
  ["Thu gọn","Collapse","Contraer","收起","折りたたむ"],
  ["Mở chat","Open chat","Abrir chat","打开聊天","チャットを開く"],
  ["Chọn AI","Choose AI","Elegir IA","选择 AI","AI を選択"],
  ["Hỏi AI","Ask AI","Preguntar","询问 AI","AI に質問"],
  ["Giao nghiên cứu","Assign research","Investigar","分配研究","研究を依頼"],
  ["Hỏi AI hoặc yêu cầu điều chỉnh Demo…","Ask AI or request a Demo change…","Pregunta o pide cambios en la demo…","询问 AI 或要求调整模拟交易…","AI への質問やデモ設定の変更…"],
  ["Mô tả ý tưởng anh muốn kiểm chứng…","Describe the idea to test…","Describe tu idea…","描述要验证的想法…","検証するアイデア…"],
  ["Lệnh chat","Chat commands","Comandos","聊天指令","チャット操作"],
  ["Shift Enter xuống dòng","Shift Enter for a new line","Mayús Enter para otra línea","Shift Enter 换行","Shift Enter で改行"],
  ["Gửi","Send","Enviar","发送","送信"],
  ["Xem lịch sử","History","Historial","查看历史","履歴"],
  ["Hội thoại đã nghỉ","Chat paused","Chat en pausa","会话已休眠","チャット休止中"],
  ["Đọc lại theo chủ đề","Recall by topic","Buscar por tema","按主题回顾","トピックで検索"],
  ["Anh muốn tìm hiểu điều gì?","What would you like to explore?","¿Qué quieres investigar?","想了解什么？","何を調べますか？"],
  ["Nhiệm vụ","Tasks","Tareas","任务","タスク"],
  ["Nhật ký hoạt động","Activity log","Registro de actividad","活动日志","活動履歴"],
  ["Tất cả","All","Todo","全部","すべて"],
  ["Nghiên cứu","Research","Investigación","研究","研究"],
  ["Cảnh báo","Alerts","Alertas","警报","アラート"],
  ["Xác nhận thao tác","Confirm action","Confirmar acción","确认操作","操作の確認"],
  ["Xác nhận","Confirm","Confirmar","确认","確認"],
  ["Hủy","Cancel","Cancelar","取消","キャンセル"],
  ["Đóng","Close","Cerrar","关闭","閉じる"],
  ["Lưu","Save","Guardar","保存","保存"],
  ["Bật","Enable","Activar","开启","有効化"],
  ["Tắt","Disable","Desactivar","关闭","無効化"],
  ["Sử dụng","Use","Usar","使用","使用"],
  ["Thoát TRACE","Quit TRACE","Salir de TRACE","退出 TRACE","TRACE を終了"],
  ["Ở lại","Stay","Quedarse","留在应用","戻る"],
  ["Giữ bảo vệ và chạy nền","Keep protection in background","Proteger en segundo plano","后台保持保护","バックグラウンドで保護"],
  ["Đóng vị thế và ở lại","Close position and stay","Cerrar posición y quedarse","平仓并留在应用","決済して続行"],
  ["Đóng vị thế rồi thoát","Close position and quit","Cerrar posición y salir","平仓并退出","決済して終了"],
  ["Giá trị tài khoản","Equity","Patrimonio","净值","有効証拠金"],
  ["Số dư","Balance","Saldo","余额","残高"],
  ["Đỉnh phiên","Session peak","Máximo de sesión","会话峰值","セッション最高値"],
  ["Vị thế từ MT5","MT5 positions","Posiciones MT5","MT5 持仓","MT5 建玉"],
  ["Hướng","Side","Dirección","方向","売買"],
  ["Khối lượng","Volume","Volumen","手数","数量"],
  ["Cắt lỗ","Stop loss","Stop loss","止损","損切り"],
  ["Chốt lời","Take profit","Take profit","止盈","利確"],
  ["Mua","Buy","Comprar","买入","買い"],
  ["Bán","Sell","Vender","卖出","売り"],
  ["Trạng thái","Status","Estado","状态","状態"],
  ["Thời điểm","Time","Hora","时间","時刻"],
  ["Sổ","Book","Registro","账本","台帳"],
  ["Kết quả ròng","Net result","Resultado neto","净收益","純損益"],
  ["Chi tiết","Details","Detalles","详情","詳細"],
  ["Ngày","Day","Día","日","日"],
  ["Tuần","Week","Semana","周","週"],
  ["Tháng","Month","Mes","月","月"],
  ["Toàn kỳ","All time","Todo el periodo","全部时间","全期間"],
  ["Có lợi","Favorable","Favorable","有利","有利"],
  ["Bất lợi","Adverse","Desfavorable","不利","不利"],
  ["Giới hạn khi kiểm tra giá","Quote limits","Límites de precio","报价限制","価格の許容範囲"],
  ["Thời gian quan sát trên Mac","Observed timings","Tiempos observados","实测耗时","計測時間"],
  ["Biến động P90","P90 move","Movimiento P90","P90 变动","P90 変動"],
  ["Số mẫu","Samples","Muestras","样本数","サンプル数"],
  ["Phản hồi từ EA","EA response","Respuesta del EA","EA 响应","EA 応答"],
  ["Cách AI tính lot","AI position sizing","Cálculo de lotes","AI 仓位计算","AI のロット計算"],
  ["Luồng","Task","Tarea","任务","タスク"],
  ["Đầu vào","Input","Entrada","输入","入力"],
  ["Lượt gần nhất","Last request","Última solicitud","上次请求","前回のリクエスト"],
  ["Trò chuyện","Chat","Chat","聊天","チャット"],
  ["Theo dõi tick và vị thế","Ticks and positions","Ticks y posiciones","报价与持仓","ティックと建玉"],
  ["Xét vào lệnh","Entry review","Revisar entrada","开仓检查","新規注文の審査"],
  ["Học từ lệnh đã đóng","Closed trade review","Operaciones cerradas","平仓复盘","決済済み取引の分析"],
  ["Không giữ","Not retained","Sin retener","未保留","保持なし"],
  ["Đã xong","Complete","Finalizado","完成","完了"],
  ["Đọc tài liệu","Reading","Lectura","阅读资料","資料の読み込み"],
  ["Lập kế hoạch","Planning","Planificación","规划","計画"],
  ["Phản biện","Review","Revisión","审查","レビュー"],
  ["So sánh","Comparison","Comparación","比较","比較"],
  ["Đứng ngoài","Abstain","Sin entrada","观望","見送り"],
  ["Phân tích từng lệnh Demo","Demo trade analysis","Análisis de demo","模拟交易分析","デモ取引の分析"],
  ["Nhóm chỉ báo tham khảo","Reference indicators","Indicadores de referencia","参考指标","参考指標"],
  ["Đi ngang","Range","Lateral","横盘","レンジ"],
  ["Nhiễu","Noise","Ruido","噪声","ノイズ"],
  ["Ít biến động","Low volatility","Baja volatilidad","低波动","低ボラティリティ"]
 ];
 const dictionary=new Map(labels.map(row=>[row[0],row]));
 const selector=document.getElementById("language");
 const originals=new WeakMap();
 let index=0;

 function translate(value){
  const text=value.trim();
  if(!index||!text)return value;
  const parts=text.split(" · ").map(part=>{
   const exact=dictionary.get(part);
   if(exact)return exact[index];
   const counted=part.match(/^([\d.,]+) (lượt|token cục bộ)$/);
   if(counted)return counted[1]+" "+dictionary.get(counted[2])[index];
   const candle=part.match(/^Chờ nến (M1|M5|M15|M30|H1) tiếp theo đóng\.$/);
   if(candle)return [dictionary.get("Chờ nến")[index],candle[1],dictionary.get("tiếp theo đóng.")[index]].join(" ");
   const field=part.match(/^(Vị thế|Lệnh chờ|Tham chiếu|Đã theo dõi|Điểm|Ngưỡng|Lần xét) ([MHo0-9.,:± -]+)( tick trên Mac)?$/);
   if(field)return dictionary.get(field[1])[index]+" "+field[2]+(field[3]?" "+dictionary.get("tick trên Mac")[index]:"");
   return part;
  });
  return value.replace(text,()=>parts.join(" · "));
 }

 function localize(node,key){
  const value=key?node.getAttribute(key):node.data;
  if(!value)return;
  const cache=originals.get(node)||{};
  const previous=cache[key];
  const source=previous?.rendered===value?previous.source:value;
  const rendered=translate(source);
  if(rendered!==value){
   if(key)node.setAttribute(key,rendered);
   else node.data=rendered;
  }
  if(rendered!==source){
   cache[key]={source,rendered};
   originals.set(node,cache);
  }else delete cache[key];
 }

 function visit(node){
  if(node.nodeType===Node.TEXT_NODE){
   if(!node.parentElement?.closest(".message,script,style,textarea,code,pre,option:not([value]),#language,[contenteditable]"))
    localize(node,"");
   return;
  }
  if(node.nodeType!==Node.ELEMENT_NODE)return;
  for(const key of ["aria-label","title","placeholder"])localize(node,key);
  for(const child of node.childNodes)visit(child);
 }

 const observer=new MutationObserver(records=>{
  for(const change of records){
   if(change.type==="attributes")localize(change.target,change.attributeName);
   else if(change.type==="characterData")visit(change.target);
   else for(const child of change.addedNodes)visit(child);
  }
 });
 function apply(code){
  observer.disconnect();
  index=Math.max(0,languages.indexOf(code));
  selector.value=languages[index];
  document.documentElement.lang=selector.value;
  visit(document.body);
  if(index)observer.observe(document.body,{childList:true,subtree:true,characterData:true,
                                          attributeFilter:["aria-label","title","placeholder"]});
 }
 selector.addEventListener("change",()=>{
  apply(selector.value);
  send("language",{value:selector.value});
 });
 apply(window.traceLanguage);
})();
