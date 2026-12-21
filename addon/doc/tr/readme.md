# Kelime Tahmincisi - Proaktif Kelime Tahmini için NVDA Eklentisi

Yazdıklarınızı izleyen ve n-gram analizini kullanarak bir sonraki kelimeyi tahmin eden bir NVDA eklentisi. Tahminler NVDA'nın kendi konuşma motoru aracılığıyla duyurulur ve klavye kısayollarıyla kabul edilebilir.

## Bunun Neden Var Olduğunu

Lightkey Pro AT gibi mevcut kelime tahmin araçları, NVDA ile kullanıldığında önemli erişilebilirlik engellerine sahiptir:

- Hareketler NVDA komutlarıyla çakışıyor
- Sistem çapında tahmin, fare tıklamasını gerektirir
- NVDA'nın yanına yapıştırıldığında kelimeler karışıyor

Bu eklenti, NVDA'nın kendi içinde çalışarak bu sorunları çözer. Harici TTS yok, panoya yapıştırma yok, fare gerekmiyor. Tahminler NVDA'nın konuşma motoru aracılığıyla konuşulur ve doğrudan NVDA'nın klavye giriş sistemi aracılığıyla eklenir.

## Özellikler

- **Proaktif tahmin:** Bir kelimeyi tamamladıktan sonra (boşluğa veya noktalama işaretine basın), NVDA tahmin edilen sonraki 5 kelimeye kadar duyuru yapar.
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
- **Kalıcı öğrenme:** Öğrenilen veriler NVDA kullanıcı yapılandırmanıza kaydedilir ve yeniden başlatmalarda birikir.
- **Ön eğitimli:** Yayınlanmış yazılar ve kısaltmalar da dahil olmak üzere yaygın İngilizce kelime çiftleri üzerine eğitilmiş n-gram verileriyle birlikte gönderilir.
- **Açma/kapatma:** Tahmini açmak veya kapatmak için NVDA+Alt+P tuşlarına basın.
- **Ayarlar paneli:** NVDA'nın Ayarlar iletişim kutusundan tahmin sayısını, bip sesini ve öğrenmeyi yapılandırın.
- **Yeniden eşlenebilir tuşlar:** Tüm kısayollar, NVDA'nın Giriş Hareketleri iletişim kutusundaki "Word Predictor" altında görünür.
- **Works in editable fields:** As a global plugin, prediction works in editable text fields, including some document, combobox, Electron, WebView, and contenteditable editors that expose an editable state. It does not predict in read-only or password fields.
- **Terminal uyumlu:** Terminal uygulamalarındaki (Windows Terminal, PowerShell, CMD, WSL, PuTTY ve 25'ten fazla diğer) tahminleri otomatik olarak devre dışı bırakır. Ayarlardan kapatılabilir.
- **Application lists:** Work in all applications except an excluded list, or only in an allowed list. Enter names separated by commas; `winword`, `winword.exe`, and a full path all work. Settings buttons and unassigned Input Gestures commands can add the current or last used application without guessing its internal name. For a browser, allowing or excluding the browser covers every site in that browser.
- **Noktalama işaretlerine duyarlı ekleme:** Bir nokta, soru işareti veya ünlem işaretinden sonra bir tahmini kabul ettiğinizde, otomatik olarak önüne bir boşluk eklenir ve ilk harf büyük harfle yazılır. Virgül, noktalı virgül veya iki nokta üst üsteden sonra büyük harf olmadan bir boşluk eklenir.

## Tuş Bağlamaları

| Anahtar | Eylem |
|-----|--------|
| NVDA+Kontrol+1 ila NVDA+Kontrol+0 | Tahmin 1-10'u kabul et (yalnızca tahminler etkin olduğunda müdahale eder) |
| NVDA+Alt+P | Kelime tahminini aç/kapat |
| NVDA+Alt+O | Talep üzerine tahminler isteyin (kısmi veya tam) |
| NVDA+Alt+L | Öğrenmeyi manuel olarak diske kaydedin |
| Unassigned | Accept the first prediction; assign a one-handed key in Input Gestures |
| Unassigned | Add the current application to the allowed or excluded list |
| Unassigned | Report Word Predictor focus information for troubleshooting |
| Unassigned | Report Word Predictor personal learning summary |

Tüm tuş atamaları, NVDA'nın Girdi Hareketleri iletişim kutusunda "Kelime Tahmincisi" kategorisi altında yeniden eşlenebilir.

## Kurulum

1. En son sürüm olan `.nvda-addon` dosyasını [Releases sayfasından](https://github.com/RareBird15/wordpredictor/releases) indirin.
2. NVDA'nın eklenti yükleyicisi aracılığıyla yüklemek için dosyayı Windows Dosya Gezgini'nden açın.
3. NVDA'yı yeniden başlatın.

## Kullanım

1. Herhangi bir metin alanına yazmaya başlayın.
2. When you press space after a word, you will hear up to 5 predictions, with a beep first only if that setting is on.
3. İlk tahmini kabul etmek için NVDA+Kontrol+1 tuşlarına, ikinci tahmin için NVDA+Kontrol+2 tuşlarına vb. basın.
4. Tahmin edilen kelime, sonunda bir boşluk bırakılarak otomatik olarak yazılır.
5. For partial-word prediction, type part of a word and press NVDA+Alt+O, or enable automatic partial-word announcements so suggestions refine aloud as you type.
6. Tahmini açmak veya kapatmak için NVDA+Alt+P tuşlarına basın.
7. Ayarları NVDA Menüsü > Ayarlar > Kelime Tahmincisi dalı altından yapılandırın.

## Nasıl Çalışır

Eklenti iki tahmin motoru kullanır:

**N-gram modeli (varsayılan):** Kneser-Ney yumuşatma ile bigram ve trigram analizini kullanır. Hızlıdır, hafiftir ve yazdıklarınızdan gerçek zamanlı olarak öğrenir. Harici bağımlılık gerekmez.

**LSTM sinir ağı (isteğe bağlı):** 6 kelimelik bir bağlam penceresine sahip, 20 milyon modern film ve TV diyaloğu (OpenSubtitles) ile eğitilmiş küçük bir dil modeli. Doğal konuşma kalıplarını anlayan bağlama duyarlı tahminler sağlar. Ayarlar > Kelime Tahmincisi'nde geçiş yapın. Onnxruntime gerektirir (paketlenmiş DLL'ler dahildir veya 'pip install onnxruntime' yoluyla yüklenir).

Her iki motor da birlikte çalışır; LSTM önce bağlama duyarlı öneriler sunar, ardından n-gram modeli kalan boşlukları kendi yazınızdan öğrenilen kelimelerle doldurur.

### N-gram Model Detayları

- **Bigramlar:** Genellikle hangi kelimelerin diğer kelimelerden sonra geldiğini izler (ör. "the" -> "system")
- **Trigramlar:** Genellikle iki kelimelik kombinasyonlardan sonra gelen kelimeleri izler (ör. "Ben" -> "değilim")
- **Kneser-Ney yumuşatma:** Tahminleri ham frekansa göre sıralamak yerine enterpolasyonlu Kneser-Ney olasılığını kullanır. Bu, sık sık ancak yalnızca belirli ifadelerde ("Yeni"den sonra "York" gibi) görünen kelimeler yerine birçok farklı bağlamda görünen kelimeleri ("the", "is", "and" gibi) ödüllendirir. Ayarlanmış olasılıklarla daha düşük dereceli n-gramlara geri dönerek, görünmeyen n-gramları incelikli bir şekilde işler.
- **Üç düzeyli enterpolasyon:** Trigram olasılığı, unigram devam olasılığıyla harmanlanan bigram olasılığıyla harmanlanır. Bu, tam bağlamda hiç görülmeyen kelimelerin bile devam olarak ne kadar yaygın olduklarına bağlı olarak bir olasılık elde ettiği anlamına gelir.
- **Kısmi eşleştirme:** Bir kelimenin bir kısmını yazdığınızda, eklenti tüm n gramlarda yazdıklarınızla başlayan kelimeleri arar ve bunları KN olasılığına göre sıralar
- **Gerçek zamanlı öğrenme:** Yazdığınız her kelime, n-gram sayısını ve türetilmiş istatistikleri günceller, böylece model, yazma stilinize uyum sağlar
- **Kalıcı depolama:** Öğrenme, NVDA kullanıcı yapılandırma dizininizdeki `wordPredictor_learned.json` dosyasına kaydedilir
- **Geriye dönük uyumlu:** v1.1.0'dan alınan mevcut öğrenilen veriler geçiş olmadan yüklenir. Orijinal frekansa dayalı davranışı geri yüklemek için ayarlardan yumuşatma kapatılabilir.

N-gram verileri bir JSON dosyası olarak saklanır ve başlangıçta yüklenir. Harici Python bağımlılığına gerek yoktur.

## Teknik Detaylar

- **NVDA sürümü:** NVDA 2026.1 veya üzerini gerektirir (Python 3.13, 64 bit)
- **Mimarlık:** Giriş takibi için `event_typedCharacter' kullanan genel eklenti
- **Tahmin motoru:** Özel n-gram uygulaması, çalışma zamanında NLTK bağımlılığı yok
- **Veri dosyası:** Bigram ve trigram sayımlarını içeren ~1,6 MB JSON dosyası
- **Yapılandırma:** NVDA'nın yapılandırmasında 'wordPredictor' tuşu altında saklanan ayarlar

## Değişiklik günlüğü

Tam sürüm geçmişi için [CHANGELOG.md](CHANGELOG.md) adresine bakın.

## Lisans

GPL v2, NVDA ile aynı.

## Yazar

Lanie Carmelo-Molinar - [lanie.work](https://lanie.work)

Bunu, mevcut kelime tahmin araçlarının ekran okuyucularla çalışmaması nedeniyle geliştiren kör bir NVDA kullanıcısı.
