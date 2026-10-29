"""Curated Google Drive connection guidance for every shipped locale."""

MESSAGES = (
    "Google Drive support is unavailable in this installation. Please update or reinstall ATBCmder.",
    "Google Drive service information could not be loaded. Check your network connection, or update or reinstall ATBCmder.",
    "Could not connect to Google Drive. Please check your network connection and try again.",
)

TRANSLATIONS: dict[str, tuple[str, str, str]] = {
    "zh_CN": (
        "此安装版本无法使用 Google 云端硬盘。请更新或重新安装 ATBCmder。",
        "无法加载 Google 云端硬盘的服务信息。请检查网络连接，或更新、重新安装 ATBCmder。",
        "无法连接到 Google 云端硬盘。请检查网络连接后重试。",
    ),
    "zh_TW": (
        "目前安裝的版本無法使用 Google 雲端硬碟。請更新或重新安裝 ATBCmder。",
        "無法載入 Google 雲端硬碟的服務資訊。請檢查網路連線，或更新、重新安裝 ATBCmder。",
        "無法連線至 Google 雲端硬碟。請檢查網路連線後再試一次。",
    ),
    "ja": (
        "このインストールでは Google ドライブを利用できません。ATBCmder を更新するか、再インストールしてください。",
        "Google ドライブのサービス情報を読み込めませんでした。ネットワーク接続を確認するか、ATBCmder を更新または再インストールしてください。",
        "Google ドライブに接続できませんでした。ネットワーク接続を確認して、もう一度お試しください。",
    ),
    "ko": (
        "현재 설치된 앱에서는 Google 드라이브를 사용할 수 없습니다. ATBCmder를 업데이트하거나 다시 설치하세요.",
        "Google 드라이브 서비스 정보를 불러올 수 없습니다. 네트워크 연결을 확인하거나 ATBCmder를 업데이트 또는 다시 설치하세요.",
        "Google 드라이브에 연결할 수 없습니다. 네트워크 연결을 확인한 후 다시 시도하세요.",
    ),
    "de": (
        "Google Drive ist in dieser Installation nicht verfügbar. Bitte aktualisieren Sie ATBCmder oder installieren Sie es erneut.",
        "Die Dienstinformationen für Google Drive konnten nicht geladen werden. Prüfen Sie die Netzwerkverbindung oder aktualisieren bzw. installieren Sie ATBCmder neu.",
        "Die Verbindung zu Google Drive konnte nicht hergestellt werden. Bitte prüfen Sie die Netzwerkverbindung und versuchen Sie es erneut.",
    ),
    "fr": (
        "Google Drive n’est pas disponible dans cette installation. Veuillez mettre à jour ou réinstaller ATBCmder.",
        "Impossible de charger les informations du service Google Drive. Vérifiez votre connexion réseau, ou mettez à jour ou réinstallez ATBCmder.",
        "Impossible de se connecter à Google Drive. Vérifiez votre connexion réseau et réessayez.",
    ),
    "es": (
        "Google Drive no está disponible en esta instalación. Actualice o reinstale ATBCmder.",
        "No se pudo cargar la información del servicio de Google Drive. Compruebe la conexión de red, o actualice o reinstale ATBCmder.",
        "No se pudo conectar con Google Drive. Compruebe la conexión de red e inténtelo de nuevo.",
    ),
    "it": (
        "Il supporto per Google Drive non è disponibile in questa installazione. Aggiorna o reinstalla ATBCmder.",
        "Impossibile caricare le informazioni del servizio Google Drive. Controlla la connessione di rete oppure aggiorna o reinstalla ATBCmder.",
        "Impossibile connettersi a Google Drive. Controlla la connessione di rete e riprova.",
    ),
    "pt": (
        "O suporte para o Google Drive não está disponível nesta instalação. Atualize ou reinstale o ATBCmder.",
        "Não foi possível carregar as informações do serviço Google Drive. Verifique a ligação de rede ou atualize ou reinstale o ATBCmder.",
        "Não foi possível ligar ao Google Drive. Verifique a ligação de rede e tente novamente.",
    ),
    "pt_BR": (
        "O suporte ao Google Drive não está disponível nesta instalação. Atualize ou reinstale o ATBCmder.",
        "Não foi possível carregar as informações do serviço Google Drive. Verifique a conexão de rede ou atualize ou reinstale o ATBCmder.",
        "Não foi possível conectar ao Google Drive. Verifique a conexão de rede e tente novamente.",
    ),
    "ru": (
        "В этой установке поддержка Google Диска недоступна. Обновите или переустановите ATBCmder.",
        "Не удалось загрузить сведения о сервисе Google Диск. Проверьте сетевое подключение, обновите или переустановите ATBCmder.",
        "Не удалось подключиться к Google Диску. Проверьте сетевое подключение и повторите попытку.",
    ),
    "uk": (
        "У цій інсталяції підтримка Google Диска недоступна. Оновіть або перевстановіть ATBCmder.",
        "Не вдалося завантажити відомості про сервіс Google Диск. Перевірте підключення до мережі, оновіть або перевстановіть ATBCmder.",
        "Не вдалося підключитися до Google Диска. Перевірте підключення до мережі та спробуйте ще раз.",
    ),
    "be": (
        "У гэтай усталёўцы падтрымка Google Дыска недаступная. Абнавіце або пераўсталюйце ATBCmder.",
        "Не ўдалося загрузіць звесткі пра сэрвіс Google Дыск. Праверце падключэнне да сеткі, абнавіце або пераўсталюйце ATBCmder.",
        "Не ўдалося падключыцца да Google Дыска. Праверце падключэнне да сеткі і паўтарыце спробу.",
    ),
    "bg": (
        "Поддръжката на Google Диск не е налична в тази инсталация. Обновете или преинсталирайте ATBCmder.",
        "Информацията за услугата Google Диск не може да се зареди. Проверете мрежовата връзка, обновете или преинсталирайте ATBCmder.",
        "Свързването с Google Диск е неуспешно. Проверете мрежовата връзка и опитайте отново.",
    ),
    "ar": (
        "دعم Google Drive غير متاح في هذا التثبيت. يُرجى تحديث ATBCmder أو إعادة تثبيته.",
        "تعذّر تحميل معلومات خدمة Google Drive. تحقّق من اتصال الشبكة، أو حدّث ATBCmder أو أعد تثبيته.",
        "تعذّر الاتصال بخدمة Google Drive. تحقّق من اتصال الشبكة وحاول مجددًا.",
    ),
    "ca": (
        "Aquesta instal·lació no permet utilitzar Google Drive. Actualitzeu o torneu a instal·lar ATBCmder.",
        "No s’ha pogut carregar la informació del servei de Google Drive. Comproveu la connexió de xarxa, o actualitzeu o torneu a instal·lar ATBCmder.",
        "No s’ha pogut connectar a Google Drive. Comproveu la connexió de xarxa i torneu-ho a provar.",
    ),
    "cs": (
        "V této instalaci není podpora Google Disku dostupná. Aktualizujte nebo přeinstalujte ATBCmder.",
        "Informace o službě Google Disk se nepodařilo načíst. Zkontrolujte připojení k síti nebo aktualizujte či přeinstalujte ATBCmder.",
        "Ke Google Disku se nepodařilo připojit. Zkontrolujte připojení k síti a zkuste to znovu.",
    ),
    "da": (
        "Google Drev er ikke tilgængeligt i denne installation. Opdater eller geninstaller ATBCmder.",
        "Tjenesteoplysningerne for Google Drev kunne ikke indlæses. Kontrollér netværksforbindelsen, eller opdater eller geninstaller ATBCmder.",
        "Der kunne ikke oprettes forbindelse til Google Drev. Kontrollér netværksforbindelsen, og prøv igen.",
    ),
    "el": (
        "Η υποστήριξη του Google Drive δεν είναι διαθέσιμη σε αυτή την εγκατάσταση. Ενημερώστε ή εγκαταστήστε ξανά το ATBCmder.",
        "Δεν ήταν δυνατή η φόρτωση των πληροφοριών της υπηρεσίας Google Drive. Ελέγξτε τη σύνδεση δικτύου ή ενημερώστε ή εγκαταστήστε ξανά το ATBCmder.",
        "Δεν ήταν δυνατή η σύνδεση στο Google Drive. Ελέγξτε τη σύνδεση δικτύου και δοκιμάστε ξανά.",
    ),
    "hr": (
        "Podrška za Google disk nije dostupna u ovoj instalaciji. Ažurirajte ili ponovno instalirajte ATBCmder.",
        "Podaci o usluzi Google disk ne mogu se učitati. Provjerite mrežnu vezu ili ažurirajte ili ponovno instalirajte ATBCmder.",
        "Povezivanje s Google diskom nije uspjelo. Provjerite mrežnu vezu i pokušajte ponovno.",
    ),
    "hu": (
        "Ebben a telepítésben nem érhető el a Google Drive támogatása. Frissítse vagy telepítse újra az ATBCmder alkalmazást.",
        "Nem sikerült betölteni a Google Drive szolgáltatásadatait. Ellenőrizze a hálózati kapcsolatot, vagy frissítse, illetve telepítse újra az ATBCmder alkalmazást.",
        "Nem sikerült csatlakozni a Google Drive-hoz. Ellenőrizze a hálózati kapcsolatot, és próbálja újra.",
    ),
    "nb": (
        "Google Disk er ikke tilgjengelig i denne installasjonen. Oppdater eller installer ATBCmder på nytt.",
        "Tjenesteinformasjonen for Google Disk kunne ikke lastes inn. Kontroller nettverkstilkoblingen, eller oppdater eller installer ATBCmder på nytt.",
        "Kunne ikke koble til Google Disk. Kontroller nettverkstilkoblingen og prøv igjen.",
    ),
    "nn": (
        "Google Disk er ikkje tilgjengeleg i denne installasjonen. Oppdater eller installer ATBCmder på nytt.",
        "Kunne ikkje laste tenesteinformasjonen for Google Disk. Kontroller nettverkstilkoplinga, eller oppdater eller installer ATBCmder på nytt.",
        "Kunne ikkje kople til Google Disk. Kontroller nettverkstilkoplinga og prøv igjen.",
    ),
    "nl": (
        "Google Drive is niet beschikbaar in deze installatie. Werk ATBCmder bij of installeer het opnieuw.",
        "De servicegegevens van Google Drive konden niet worden geladen. Controleer de netwerkverbinding, of werk ATBCmder bij of installeer het opnieuw.",
        "Kan geen verbinding maken met Google Drive. Controleer de netwerkverbinding en probeer het opnieuw.",
    ),
    "pl": (
        "Obsługa Dysku Google jest niedostępna w tej instalacji. Zaktualizuj lub zainstaluj ponownie ATBCmder.",
        "Nie udało się wczytać informacji o usłudze Dysk Google. Sprawdź połączenie sieciowe albo zaktualizuj lub zainstaluj ponownie ATBCmder.",
        "Nie udało się połączyć z Dyskiem Google. Sprawdź połączenie sieciowe i spróbuj ponownie.",
    ),
    "ro": (
        "Google Drive nu este disponibil în această instalare. Actualizați sau reinstalați ATBCmder.",
        "Nu s-au putut încărca informațiile serviciului Google Drive. Verificați conexiunea la rețea sau actualizați ori reinstalați ATBCmder.",
        "Nu s-a putut realiza conexiunea la Google Drive. Verificați conexiunea la rețea și încercați din nou.",
    ),
    "sk": (
        "V tejto inštalácii nie je podpora Disku Google dostupná. Aktualizujte alebo preinštalujte ATBCmder.",
        "Informácie o službe Disk Google sa nepodarilo načítať. Skontrolujte sieťové pripojenie alebo aktualizujte či preinštalujte ATBCmder.",
        "K Disku Google sa nepodarilo pripojiť. Skontrolujte sieťové pripojenie a skúste to znova.",
    ),
    "sl": (
        "Podpora za Google Drive v tej namestitvi ni na voljo. Posodobite ali znova namestite ATBCmder.",
        "Podatkov o storitvi Google Drive ni bilo mogoče naložiti. Preverite omrežno povezavo ali posodobite oziroma znova namestite ATBCmder.",
        "Povezava z Google Drive ni uspela. Preverite omrežno povezavo in poskusite znova.",
    ),
    "sr": (
        "Подршка за Google диск није доступна у овој инсталацији. Ажурирајте или поново инсталирајте ATBCmder.",
        "Није могуће учитати податке о услузи Google диск. Проверите мрежну везу или ажурирајте или поново инсталирајте ATBCmder.",
        "Повезивање са Google диском није успело. Проверите мрежну везу и покушајте поново.",
    ),
    "sr@latin": (
        "Podrška za Google disk nije dostupna u ovoj instalaciji. Ažurirajte ili ponovo instalirajte ATBCmder.",
        "Nije moguće učitati podatke o usluzi Google disk. Proverite mrežnu vezu ili ažurirajte ili ponovo instalirajte ATBCmder.",
        "Povezivanje sa Google diskom nije uspelo. Proverite mrežnu vezu i pokušajte ponovo.",
    ),
    "tr": (
        "Bu kurulumda Google Drive desteği kullanılamıyor. Lütfen ATBCmder uygulamasını güncelleyin veya yeniden yükleyin.",
        "Google Drive hizmet bilgileri yüklenemedi. Ağ bağlantınızı kontrol edin veya ATBCmder uygulamasını güncelleyin ya da yeniden yükleyin.",
        "Google Drive’a bağlanılamadı. Ağ bağlantınızı kontrol edip yeniden deneyin.",
    ),
}
