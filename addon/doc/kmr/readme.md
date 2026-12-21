# WordPredictor - Pêveka NVDA ji bo Pêşbîniya Peyvan a Proaktîf

Pêvekek NVDA ye ku tiştê ku hûn dinivîsin dişopîne û peyva din bi karanîna analîza n-gram pêşbînî dike. Pêşbînî bi rêya motora axaftinê ya NVDA-yê bi xwe têne ragihandin û dikarin bi kurtebirên klavyeyê werin pejirandin.

## Çima Ev He ye

Amûrên pêşbînîkirina peyvan ên heyî yên mîna Lightkey Pro AT dema ku bi NVDA re têne bikar anîn astengiyên gihîştinê yên girîng hene:

- Jest bi fermanên NVDA re nakok in
- Pêşbîniya tevahiya pergalê hewceyê tikandina mişkê ye
- Dema ku li kêleka NVDA tê zeliqandin, peyv tên tevlihevkirin.

Ev pêvek bi xebata di hundirê NVDA de van pirsgirêkan çareser dike. TTS-ya derveyî tune ye, pêvekirina li ser clipboardê tune ye, mişk jî pêwîst nîne. Pêşbînî bi rêya motora axaftinê ya NVDA-yê têne gotin û rasterast bi rêya pergala têketina klavyeyê ya NVDA-yê têne danîn.

## Taybetmendî

- **Pêşbînîkirina proaktîf:** Piştî ku hûn peyvekê temam dikin (valahî an jî nîşaneyên rastnivîsê bikirtînin), NVDA heta 5 peyvên pêşbînîkirî yên din radigihîne.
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
- **Fêrbûna domdar:** Daneyên fêrbûyî di mîhenga bikarhênerê NVDA-ya we de têne hilanîn û di navbera ji nû ve destpêkirinê de kom dibin.
- **Pêş-perwerdekirî:** Bi daneyên n-gramê yên ku li ser nivîsên weşandî û cotên peyvên hevpar ên Îngilîzî, tevî kurtkirinan, hatine perwerdekirin, tê şandin.
- **Vekirin/Guherandin:** Ji bo vekirin an girtinê pêşbîniyê NVDA+Alt+P bikirtînin.
- **Panela Mîhengan:** Ji pencereya diyaloga Mîhengan a NVDAyê hejmartina pêşbîniyan, bip û fêrbûnê mîheng bike.
- **Bişkokên ji nû ve nexşandî:** Hemû kurtebir di bin "Pêşbînkerê Peyvan" de di diyaloga Jestên Têketinê ya NVDA de xuya dibin.
- **Works in editable fields:** As a global plugin, prediction works in editable text fields, including some document, combobox, Electron, WebView, and contenteditable editors that expose an editable state. It does not predict in read-only or password fields.
- **Hişyarê Termînalê:** Pêşbîniyê di sepanên termînalê de bixweber neçalak dike (Windows Terminal, PowerShell, CMD, WSL, PuTTY, û 25+ yên din). Dikare di mîhengan de were vemirandin.
- **Application lists:** Work in all applications except an excluded list, or only in an allowed list. Enter names separated by commas; `winword`, `winword.exe`, and a full path all work. Settings buttons and unassigned Input Gestures commands can add the current or last used application without guessing its internal name. For a browser, allowing or excluding the browser covers every site in that browser.
- **Danîna xalbendîyê bi hişyariya nîşanan:** Dema ku hûn pêşbîniyek piştî xalekê, nîşana pirsê, an xala bangê qebûl dikin, ew bixweber valahiya pêşîn lê zêde dike û tîpa yekem mezin dike. Piştî virgulê, xalxalekê, an xala duyemîn, ew valahiya pêşîn bêyî mezinkirin lê zêde dike.

## Girêdanên Mifteyê

| Kilît | Çalakî |
|-----|--------|
| NVDA+Control+1 heta NVDA+Control+0 | Pêşbîniya 1-10 qebûl dike (tenê dema ku pêşbînî çalak in tê girtin) |
| NVDA+Alt+P | Pêşbînîkirina peyvan vekirî/vemirîne |
| NVDA+Alt+O | Pêşbîniyan li ser daxwazê daxwaz bike (qismî an tevahî) |
| NVDA+Alt+L | Fêrbûnê bi destan li ser dîskê tomar bike |
| Unassigned | Accept the first prediction; assign a one-handed key in Input Gestures |
| Unassigned | Add the current application to the allowed or excluded list |
| Unassigned | Report Word Predictor focus information for troubleshooting |
| Unassigned | Report Word Predictor personal learning summary |

Hemû girêdanên bişkokan dikarin di diyaloga Jestên Têketinê ya NVDA-yê de di bin kategoriya "Pêşbînkerê Peyvan" de ji nû ve werin nexşekirin.

## Lêkirinî

1. Pelê `.nvda-addon` yê guhertoya herî dawî ji [rûpela berdanan](https://github.com/RareBird15/wordpredictor/releases ) dakêşin.
2. Ji bo sazkirina wê bi rêya sazkerê pêveka NVDA-yê, pelê ji Windows File Explorer vekin.
3. NVDA-yê ji nû ve bidin destpêkirin.

## Bikaranîn

1. Li her qadeke nivîsê dest bi nivîsandinê bike.
2. When you press space after a word, you will hear up to 5 predictions, with a beep first only if that setting is on.
3. Ji bo qebûlkirina pêşbîniya yekem NVDA+Control+1, ji bo ya duyem NVDA+Control+2, û hwd. bikirtînin.
4. Peyva pêşbînîkirî bixweber bi valahiyek li dû wê tê nivîsandin.
5. For partial-word prediction, type part of a word and press NVDA+Alt+O, or enable automatic partial-word announcements so suggestions refine aloud as you type.
6. Ji bo çalakkirin an jî girtina pêşbîniyê NVDA+Alt+P bikirtînin.
7. Mîhengan di Menûya NVDA > Mîheng > Pêşbînkerê Peyvan de mîheng bike.

## Çawa Kar Dike

Pêvek du motorên pêşbînîkirinê bikar tîne:

**Modela N-gram (xwerû):** Analîza bigram û trigram bi nermkirina Kneser-Ney bikar tîne. Lez, sivik, û di wextê rast de ji nivîsandina we fêr dibe. Pêdivî bi girêdanên derveyî tune.

**Tora demarî ya LSTM (vebijarkî):** Modelek zimanekî piçûk ku li ser 20 milyon nîşanekan ji diyalogên fîlm û TV-yên nûjen (OpenSubtitles) hatiye perwerdekirin, bi pencereyeke çarçoveyê ya 6 peyvan. Pêşbîniyên haydar ji çarçoveyê peyda dike ku qalibên axaftinê yên xwezayî fam dikin. Di Mîhengan de > Pêşbînkerê Peyvan biguhezîne. Onnxruntime hewce dike (DLL-yên pakêt tê de hene, an jî bi rêya `pip install onnxruntime` saz bike).

Her du motor bi hev re dixebitin - LSTM pêşî pêşniyarên haydar ji çarçoveyê peyda dike, dûv re modela n-gram cîhên mayî bi peyvên ku ji nivîsandina we bi xwe hatine hîn kirin tijî dike.

### Hûrguliyên Modela N-gramê

- **Bigrams:** Dişopîne ka kîjan peyv bi gelemperî li dû peyvên din tên (mînak, "the" -> "system")
- **Trîgram:** Dişopîne ka kîjan peyv bi gelemperî li dû kombînasyonên du-peyvan tên (mînak, "Ez im" -> "ne")
- **Nermkirina Kneser-Ney:** Li şûna rêzkirina pêşbîniyan li gorî frekansa xav, îhtîmala Kneser-Ney ya navberkirî bikar tîne. Ev peyvên ku di gelek çarçoveyên cûda de xuya dibin (wek "the", "e", "and") li ser peyvên ku pir caran lê tenê di hevokên taybetî de xuya dibin (wek "York" piştî "New") xelat dike. n-gramên nedîtî bi vegerandina n-gramên rêza nizmtir bi îhtîmalên sererastkirî bi xweşikî birêve dibe.
- **Interpolasyona sê-astî:** Îhtîmala trigramê bi îhtîmala bigramê re têkel dibe, ku ew jî bi îhtîmala berdewamiya unigramê re têkel dibe. Ev tê vê wateyê ku tewra peyvên ku qet di çarçoveya rast de nayên dîtin jî li gorî ku ew çiqas wekî berdewamî gelemperî ne, îhtîmalek digirin.
- **Hevberdana qismî:** Dema ku hûn beşek ji peyvekê dinivîsin, pêvek li hemî n-graman li peyvên ku bi tiştê ku we nivîsandiye dest pê dikin digere û wan li gorî îhtîmala KN rêz dike.
- **Fêrbûna demrast:** Her peyvek ku hûn dinivîsin hejmartinên n-gram û statîstîkên wergirtî nûve dike, ji ber vê yekê model li gorî şêwaza nivîsandina we diguhere.
- **Hilanîna mayînde:** Fêrbûn di peldanka mîhengkirina bikarhênerê NVDA-ya we de li `wordPredictor_learned.json` tê tomarkirin.
- **Lihevhatî bi paşve:** Daneyên heyî yên fêrbûyî ji barkirinên v1.1.0 bêyî koçberiyê. Nermkirin dikare di mîhengan de were vemirandin da ku tevgera orîjînal a li ser bingeha frekansê vegerîne.

Agahiyên n-gram wekî pelê JSON têne hilanîn û di destpêkê de têne barkirin. Pêdivî bi girêdanên Pythonê yên derveyî nîne.

## Agahiyên Teknîkî

- **Guhertoya NVDA:** Pêwîstî bi NVDA 2026.1 an jî guhertoyên nûtir heye (Python 3.13, 64-bit)
- **Mîmarî:** Pêveka gerdûnî `event_typedCharacter` ji bo şopandina têketinê bikar tîne
- **Motora pêşbînîkirinê:** Pêkanîna n-gram a xwerû, di dema xebitandinê de girêdayîbûna NLTK tune
- **Pelê daneyan:** Pelê JSON ê ~1.6 MB bi hejmartinên bigram û trigram
- **Config:** Mîhengên ku di mîhenga NVDA'yê de di bin mifteya `wordPredictor` de hatine hilanîn

## Guhertinname

Ji bo dîroka tevahî ya guhertoyê li [CHANGELOG.md](CHANGELOG.md) binêre.

## Lîsans

GPL v2, heman wekî NVDA.

## Nivîskar

Lanie Carmelo-Molinar - [lanie.work](https://lanie.work)

Bikarhênerekî NVDA yê kor ku ev çêkiriye ji ber ku amûrên pêşbînîkirina peyvan ên heyî bi xwendevanên ekranê re kar nakin.
