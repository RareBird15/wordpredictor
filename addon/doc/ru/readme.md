# WordPredictor - Дополнение NVDA для упреждающего прогнозирования слов

Дополнение для NVDA, которое отслеживает вводимый текст и предсказывает следующее слово с помощью n-граммного анализа. Предсказания озвучиваются собственным речевым движком NVDA и могут быть приняты с помощью сочетаний клавиш.

## Почему это существует

Существующие инструменты прогнозирования слов, такие как Lightkey Pro AT, создают значительные барьеры для обеспечения доступности при использовании с NVDA:

- Жесты конфликтуют с командами NVDA
- Для прогнозирования в масштабах всей системы требуется щелчок мыши
- Слова искажаются при вставке вместе с NVDA

Это дополнение решает эти проблемы, работая непосредственно в NVDA. Не требуется внешний синтезатор речи, вставка из буфера обмена или мышь. Предсказания произносятся через речевой движок NVDA и вставляются непосредственно через систему ввода с клавиатуры NVDA.

## Возможности

- **Упреждающее предсказание:** После завершения слова (нажатие пробела или знака препинания) NVDA озвучивает до 5 предсказанных следующих слов.
- **Partial-word prediction:** Suggestions refine on every character as you type. Press NVDA+Alt+O to hear them on demand, or turn on automatic partial-word announcements in Settings. Automatic partial announcements use the same number-of-predictions setting as next-word and on-demand predictions.
- **Speech with or without a beep:** The beep and spoken predictions are separate settings, so predictions can be spoken without a beep.
- **Prediction pitch:** Predictions can be spoken at a higher or lower pitch than normal NVDA speech. Set the pitch change from -50 to 100 in Settings; 0 keeps normal pitch. Some synthesizers ignore pitch changes.
- **Concise partial announcements:** Automatic partial suggestions can omit the word “Suggestions” so the first useful word is spoken before typing echo interrupts it. Labeled announcements remain the default.
- **Optional Tab acceptance:** Tab can accept the first partial-word prediction, Lightkey-style, only if enabled in Settings. It is off by default because Tab normally moves out of edit boxes. Escape dismisses predictions so the next Tab moves focus normally. Space is never used for acceptance.
- **Partial announcement delay:** Spoken partial-word suggestions wait 150 milliseconds by default after typing. The delay can be set from 0 to 1000 milliseconds in Settings; shorter feels faster, longer reduces chatter.
- **Keyboard selection:** Press NVDA+Control+1 through NVDA+Control+0 to accept a prediction. The word is typed automatically, followed by a space. If you then type punctuation, that space is removed so the punctuation sits directly after the word.
- **Optional number-key selection:** After predictions are announced, plain number keys 1 through 0 can accept them for a few seconds. This is off by default because it can capture a digit you meant to type; Escape cancels, typing letters cancels, and numbers type normally after the window ends.
- **One-handed acceptance option:** “Accept the first prediction” has no default key. Assign a key that is safe in your applications through NVDA Input Gestures. WordPredictor does not take over Space, because Space must still type a space. Tab acceptance is available only as an opt-in setting for partial-word predictions; Escape dismisses predictions so the next Tab moves focus normally.
- **Learns from your writing:** The n-gram model updates in real time as you type, learning your vocabulary and word patterns. Personal words get a ranking boost, capitalization such as WordPredictor is preserved, and learning saves periodically as well as on exit.
- **Постоянное обучение:** Полученные данные сохраняются в пользовательском файле конфигурации NVDA и накапливаются при перезапусках.
- **Предварительное обучение:** Поставляется с n-граммными данными, обученными на опубликованных текстах и распространённых английских словосочетаниях, включая сокращения.
- **Включение/выключение:** Нажмите NVDA+Alt+P, чтобы включить или выключить предсказание.
- **Панель настроек:** Настройте количество предсказаний, звуковой сигнал и обучение в диалоге настроек NVDA.
- **Переназначаемые клавиши:** Все сочетания клавиш отображаются в "Предсказатель Слов" в диалоге жестов ввода NVDA.
- **Works in editable fields:** As a global plugin, prediction works in editable text fields, including some document, combobox, Electron, WebView, and contenteditable editors that expose an editable state. It does not predict in read-only or password fields.
- **Учитывает особенности терминала:** Автоматически отключает функцию подсказок в терминальных приложениях (Windows Terminal, PowerShell, CMD, WSL, PuTTY и более 25 других). Можно отключить в настройках.
- **Application lists:** Work in all applications except an excluded list, or only in an allowed list. Enter names separated by commas; `winword`, `winword.exe`, and a full path all work. Settings buttons and unassigned Input Gestures commands can add the current or last used application without guessing its internal name. For a browser, allowing or excluding the browser covers every site in that browser.
- **Вставка с учётом пунктуации:** Если вы принимаете предсказание после точки, вопросительного знака или восклицательного знака, автоматически добавляется пробел и первая буква пишется с заглавной буквы. После запятой, точки с запятой или двоеточия добавляется пробел без написания заглавной буквы.

## Назначение Клавиш

| Клавиша | Действие |
|-----|--------|
| От NVDA+Control+1 до NVDA+Control+0 | Принимать прогнозы от 1 до 10 (перехваты только при активных прогнозах) |
| NVDA+Alt+P | Включение/выключение прогнозирования слов |
| NVDA+Alt+O | Запросить прогнозы по требованию (частичные или полные) |
| NVDA+Alt+L | Сохранить обучающие материалы на диск вручную |
| Unassigned | Accept the first prediction; assign a one-handed key in Input Gestures |
| Unassigned | Add the current application to the allowed or excluded list |
| Unassigned | Report Word Predictor focus information for troubleshooting |
| Unassigned | Report Word Predictor personal learning summary |

Все сочетания клавиш можно переназначить в диалоге жестов ввода NVDA в категории "Предсказатель Слов".

## Установка

1. Загрузите файл последнего выпуска `.nvda-addon` [со страницы выпусков](https://github.com/RareBird15/wordpredictor/releases).
2. Откройте файл в проводнике Windows, чтобы установить его с помощью установщика дополнений NVDA.
3. Перезапустите NVDA.

## Использование

1. Начните вводить текст в любом текстовом поле.
2. When you press space after a word, you will hear up to 5 predictions, with a beep first only if that setting is on.
3. Нажмите NVDA+Control+1 для принятия первого предсказания, NVDA+Control+2 - для второго и так далее.
4. Предсказанное слово вводится автоматически с пробелом в конце.
5. For partial-word prediction, type part of a word and press NVDA+Alt+O, or enable automatic partial-word announcements so suggestions refine aloud as you type.
6. Нажмите NVDA+Alt+P, чтобы включить или выключить функцию прогнозирования.
7. Настройте параметры в меню NVDA > Настройки > Предсказатель слов.

## Как это работает

В этом дополнении используются два механизма прогнозирования:

**N-грамная модель (по умолчанию):** Использует анализ биграмм и триграмм с сглаживанием Кнезера-Нея. Быстрая, легковесная и обучается на основе вашего текста в реальном времени. Не требует внешних зависимостей.

**Нейронная сеть LSTM (необязательно):** Небольшая языковая модель, обученная на 20 миллионах токенов современных диалогов из фильмов и сериалов (OpenSubtitles), с контекстным окном из 6 слов. Обеспечивает контекстно-зависимые прогнозы, которые понимают естественные разговорные модели. Включается в Настройках > Прогнозирование слов. Требуется onnxruntime (входящие в комплект DLL-файлы включены или установите через `pip install onnxruntime`).

Оба механизма работают вместе - сначала LSTM предоставляет контекстно-зависимые подсказки, а затем n-граммовая модель заполняет оставшиеся места словами, полученными из вашего собственного текста.

### Подробности N-граммовой модели

- **Биграммы:** Отслеживают, какие слова часто следуют за другими словами (например, "the" -> "system")
- **Триграммы:** Отслеживает, какие слова часто следуют за сочетаниями из двух слов (например, "I am" -> "not")
- **Сглаживание Кнезера-Нея:** Вместо ранжирования предсказаний по частоте встречаемости используется интерполированная вероятность Кнезера-Нея. Это вознаграждает слова, которые встречаются во многих различных контекстах (например, "the", "is", "and"), по сравнению со словами, которые встречаются часто, но только в определённых фразах (например, "York" после "New"). Правильно обрабатывает неизвестные n-граммы, возвращаясь к n-граммам более низкого порядка с скорректированными вероятностями.
- **Трёхуровневая интерполяция:** Вероятность триграммы смешивается с вероятностью биграммы, которая, в свою очередь, смешивается с вероятностью продолжения униграммы. Это означает, что даже слова, никогда не встречавшиеся в точном контексте, всё равно получают вероятность, основанную на том, насколько часто они встречаются в качестве продолжений.
- **Частичное совпадение:** Когда вы вводите часть слова, дополнение ищет во всех n-граммах слова, начинающиеся с введённого вами слова, и ранжирует их по вероятности KN
- **Обучение в реальном времени:** Каждое набранное вами слово обновляет количество n-грамм и производную статистику, поэтому модель адаптируется к вашему стилю письма
- **Постоянное хранение:** Результаты обучения сохраняются в файл `wordPredictor_learned.json` в каталоге конфигурации пользователя NVDA
- **Обратная совместимость:** Используются существующие данные, полученные из версии 1.1.0, без миграции. Сглаживание можно отключить в настройках, чтобы восстановить исходное поведение, основанное на частоте.

Данные n-грамм хранятся в виде JSON-файла и загружаются при запуске. Внешние зависимости Python не требуются.

## Технические подробности

- **Версия NVDA:** Требуется NVDA 2026.1 или выше (Python 3.13, 64-бит)
- **Архитектура:** Глобальный плагин, использующий `event_typedCharacter` для отслеживания ввода
- **Механизм прогнозирования:** Собственная реализация n-грамм, отсутствие зависимости от NLTK во время выполнения
- **Файл данных:** файл JSON размером ~1,6 МБ с подсчётом биграмм и триграмм
- **Конфигурация:** Настройки хранятся в конфигурации NVDA по ключу `wordPredictor`

## Журнал изменений

Смотрите [CHANGELOG.md](CHANGELOG.md) Для просмотра полной истории версий.

## Лицензия

GPL v2, как и NVDA.

## Автор

Lanie Carmelo-Molinar - [lanie.work](https://lanie.work)

Этот код был создан незрячим пользователем NVDA, потому что существующие инструменты прогнозирования слов не работают с программами чтения с экрана.
