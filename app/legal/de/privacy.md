# Datenschutzerklärung

Hi-Fi Bridge · Begleitapp für Android, iOS und iPadOS · Stand 26. Dezember 2026

Verantwortlich für diese Seiten und die Bearbeitung deiner Anfragen ist Oliver Meyer. Für Datenschutz und Support erreichst du mich unter olm@cativa.net.

## Was die App mit deiner Bridge austauscht

Du brauchst kein Konto beim Entwickler. Die App sucht per mDNS im lokalen Netzwerk nach Bridges oder verbindet sich mit einer von dir angegebenen Adresse. Dabei verarbeitet sie Gerätenamen, Netzwerkadressen und Verbindungsstatus. Auf iPhone und iPad fragt die App nach Zugriff auf das lokale Netzwerk, um Bridges zu finden und zu erreichen. Für Bluetooth-Funktionen kann Android nach der Berechtigung für Geräte in der Nähe fragen. Die App verwendet Informationen zu gekoppelten Geräten wie Namen, Bluetooth-Adressen und Verbindungszustand.

Zur Anmeldung übermittelt die App dein Gerätepasswort an die Bridge. Für spätere Zugriffe speichert sie Zugriffstoken statt des Gerätepassworts. Über HTTPS sendet sie Steuerbefehle und die von dir eingegebenen Einstellungen, etwa WLAN-Zugangsdaten, MQTT-Konfiguration und Wiedergabeziele. Sie ruft außerdem Status, Titel und Interpret ab. Android-Widgets können diese Angaben auch bei geschlossener App aktualisieren und auf dem Startbildschirm anzeigen.

## Wer Daten erhält

Die Verbindung führt zu der von dir gewählten Bridge, gegebenenfalls über einen von dir eingerichteten Proxy. Wer die Bridge, den Proxy oder angebundene Systeme wie MQTT-Broker und Musikserver betreibt, kann je nach Konfiguration Daten verarbeiten und protokollieren. Verwende nur vertrauenswürdige Ziele. Die App sendet dem Entwickler keine Nutzungsstatistiken oder automatischen Absturzberichte und enthält keine Werbe-SDKs.

## Speicherung und Löschung

Auf dem Handy bleiben unter anderem Bridge-Adressen, Namen, Zertifikatsinformationen, Einstellungen und unter Android der Widget-Status gespeichert. Zugangstoken und gegebenenfalls Proxy-Zugangsdaten liegen im geschützten Speicher der App. Token können bis zum Widerruf gültig bleiben. Auf iPhone und iPad liegen Token und Proxy-Zugangsdaten im Schlüsselbund des Geräts. Entferne jede Bridge im App-Menü, bevor du die App löschst. Schlüsselbundeinträge können eine Deinstallation überdauern. Lösche unter Android anschließend für einen vollständigen lokalen Neustart den App-Speicher. Widerrufe bei Verlust des Handys den Zugriff auf der Bridge unter Einstellungen → Sicherheit. Daten auf der Bridge und in anderen Systemen werden separat verwaltet.

## Kontakt und Website

Wenn du mir schreibst, verarbeite ich deine E-Mail-Adresse, Nachricht und freiwillige Anhänge über die beteiligten Maildienste, um dein Anliegen zu beantworten. Ich lösche die Korrespondenz, sobald sie dafür nicht mehr erforderlich ist, soweit keine gesetzlichen Aufbewahrungspflichten bestehen.

Beim Besuch dieser Seiten verarbeitet GitHub Pages technische Anfragedaten und protokolliert IP-Adressen zur Sicherheit. Dabei kann eine Verarbeitung in den USA stattfinden. Angaben zu Speicherfristen und Garantien für internationale Übermittlungen findest du in der Datenschutzerklärung von GitHub unter https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement.

## Deine Rechte

Grundlage für die Bearbeitung von Anfragen und die sichere Bereitstellung dieser Informationen ist mein berechtigtes Interesse an Support und sicherem Betrieb nach Art. 6 Abs. 1 lit. f DSGVO. Du kannst aus Gründen deiner besonderen Situation widersprechen. Je nach Voraussetzungen hast du Anspruch auf Auskunft, Berichtigung, Löschung, Einschränkung und Datenübertragbarkeit. Schreibe dafür an olm@cativa.net. Du kannst dich außerdem bei einer Datenschutzaufsichtsbehörde beschweren.
