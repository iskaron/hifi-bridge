# Privacy policy

Hi-Fi Bridge · Android, iOS and iPadOS companion app · 26 December 2026

Oliver Meyer is responsible for these pages and for handling your requests. Contact me at olm@cativa.net for privacy questions and support.

## What the app exchanges with your bridge

You do not need an account with the developer. The app discovers bridges on the local network using mDNS or connects to an address you provide. It processes device names, network addresses and connection status. On iPhone and iPad, the app requests local network access to find and connect to bridges. Android may request Nearby devices permission for Bluetooth features. The app uses paired device information such as names, Bluetooth addresses and connection status.

To sign in, the app sends your device password to the bridge. It stores access tokens instead of the device password for future access. Over HTTPS it sends commands and settings that you enter, such as Wi-Fi credentials, MQTT configuration and playback destinations. It also retrieves status, track titles and artist names. Android widgets may refresh this information while the app is closed and show it on the home screen.

## Who receives data

The app connects to the bridge you choose, possibly through a proxy you configure. Operators of the bridge, proxy and connected systems such as MQTT brokers and music servers may process and log data depending on their configuration. Use only destinations you trust. The app sends no usage analytics or automatic crash reports to the developer and includes no advertising SDKs.

## Storage and deletion

The phone retains bridge addresses, names, certificate information, settings and, on Android, widget state. The app keeps access tokens and any proxy credentials in protected storage. Tokens may remain valid until revoked. On iPhone and iPad, tokens and proxy credentials are stored in the device’s Keychain. Remove each bridge in the app before deleting it. Keychain items may survive uninstallation. On Android, clear app storage after removing the bridges for a full local reset. If you lose your phone, revoke access on the bridge under Settings → Security. Data on the bridge and other systems is managed separately.

## Contact and website

When you write to me, I process your email address, message and any attachments you provide through the email services involved to answer your request. I delete correspondence when it is no longer needed for that purpose, subject to statutory retention obligations.

When you visit these pages, GitHub Pages processes technical request data and logs IP addresses for security. Processing may take place in the United States. For retention periods and safeguards for international transfers, see GitHub’s privacy statement at https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement.

## Your rights

I rely on my legitimate interest in providing support and securely hosting this information under Article 6(1)(f) GDPR. You may object on grounds relating to your particular situation. Depending on the applicable conditions, you can request access, correction, erasure, restriction and data portability. Write to olm@cativa.net. You can also lodge a complaint with a data protection authority.
