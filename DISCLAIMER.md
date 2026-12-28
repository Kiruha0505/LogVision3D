# Ответственное использование LogVision 3D

LogVision 3D помогает анализировать журналы и находить возможные причины сбоев. Эти рекомендации не изменяют [лицензию MIT](LICENSE) и не вводят дополнительных условий лицензирования.

## Доступ к данным

Используйте журналы собственных систем или получите разрешение владельца на их сбор и анализ. Техническая возможность прочитать файл сама по себе не подтверждает наличие разрешения. Не используйте приложение для скрытого наблюдения, обхода ограничений доступа или передачи чужих данных без разрешения.

Пользователь и организация, которая разворачивает систему, отвечают за свои действия с данными в соответствии с применимым законодательством. До подключения источников определите, какие данные разрешено собирать, кому они доступны и когда их нужно удалить.

## Конфиденциальность

Исключайте пароли, токены, персональные и коммерчески чувствительные данные ещё на стороне источника. Маскирование по шаблонам может пропустить секреты. В одной установке журнал доступен всем авторизованным пользователям. Не публикуйте рабочие журналы, ключи и снимки экрана с данными компании в GitHub Issues. См. [меры защиты](SECURITY.md).

## Ограничения анализа и ответственности

Система может ошибочно объединить сообщения, пропустить событие или неверно оценить приоритет. Проверяйте рекомендации по исходным журналам и независимым показателям. Сохраняйте отдельную резервную копию важных данных.

Программа предоставляется «как есть». Положения об отсутствии гарантий и ограничении ответственности изложены в [LICENSE](LICENSE) и применяются в пределах, допускаемых законом.

## Responsible use

Collect and process only logs you are authorized to access. Do not use LogVision for unauthorized monitoring, access or disclosure. Operators are responsible for their handling of data under applicable law. Limit access and retention, redact sensitive data before collection and keep independent backups. All signed-in users of an installation share the journal. Never post real logs or credentials in public issues.

Automated grouping, priorities and recommendations can be wrong. Verify findings before acting. The software is provided as is, subject to the warranty disclaimer and liability provisions in the [MIT License](LICENSE) to the extent allowed by applicable law. This notice adds no license restrictions. See [security guidance](SECURITY.md).
