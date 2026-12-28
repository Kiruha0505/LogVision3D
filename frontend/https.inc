listen 443 ssl;
ssl_certificate /etc/logvision/tls/fullchain.pem;
ssl_certificate_key /etc/logvision/tls/privkey.pem;
ssl_protocols TLSv1.2 TLSv1.3;
ssl_session_tickets off;
ssl_session_cache shared:TLS:10m;
