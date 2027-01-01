# Совместимость зависимостей

## Обновления после 1.0.0

В одной сборке проверяются FastAPI 0.168.5, Pydantic 2.14.4, Psycopg 3.3.11, redis-py 8.2.1, tokenizers 1.0.1, Manrope Variable и JetBrains Mono 6.0.0. Версия сервера Redis не меняется.

- [Шесть обновлений без tokenizers](https://github.com/Kiruha0505/LogVision3D/actions/runs/53041663274) прошли Demo и Live по HTTPS. Дополнительная проверка шрифтов в Chrome выявила ошибку загрузки. Vite теперь оставляет даже малые файлы WOFF2 отдельными ресурсами. Политика CSP разрешает загрузку шрифтов только с собственного сервера. Проверка ожидает загрузки обеих гарнитур.
- [Простая замена tokenizers](https://github.com/Kiruha0505/LogVision3D/actions/runs/53041663361) нарушила запуск ML-обработчика. Новая версия требует настроить Padding и Truncation перед вызовом compile(). На 79 синтетических примерах, включая длинный ввод, идентификаторы токенов, маски, типы и векторы MiniLM совпали с 0.22.1. Регрессионный тест проверяет предел 128 токенов и заполнение короткого ввода.
- [Python 3.15 slim](https://github.com/Kiruha0505/LogVision3D/actions/runs/53041663358) отложен. При установке зависимостей в Linux pip не нашёл совместимого пакета onnxruntime 1.23.2. В версии 1.0.0 использовался Python 3.12. Переход требует отдельной проверки ONNX Runtime и повторного сравнения векторов.

## Проверка обновлений для v0.1.0

Базовая версия — 7aed8c0. В таблице приведён результат применения каждого предложения Dependabot к этой версии по отдельности. Для npm запускались npm ci, проверка типов и сборка Vite в Docker. Для Python-библиотек запускались pip check и 16 тестов в изолированных контейнерах без сети. Восемь интеграционных проверок требуют работающего стека и выполняются отдельно для итогового набора.

| PR | Обновление | Проверка и решение |
|---|---|---|
| [1](https://github.com/Kiruha0505/LogVision3D/pull/1) | Python 3.12 → 3.15 slim | Отложено. При установке NumPy 2.2.6 pip выбрал исходники, а в slim отсутствовал компилятор. Для перехода нужно отдельно проверить бинарные пакеты всего ML-стека |
| [2](https://github.com/Kiruha0505/LogVision3D/pull/2) | Node 22 → 26 Alpine | Сборка прошла. Node используется только на этапе сборки |
| [3](https://github.com/Kiruha0505/LogVision3D/pull/3) | scikit-learn 1.10.0 | 16 тестов прошли |
| [4](https://github.com/Kiruha0505/LogVision3D/pull/4) | TypeScript 7.1.2 | Ошибка TS2882 при импорте CSS. После подключения vite/client сборка прошла |
| [5](https://github.com/Kiruha0505/LogVision3D/pull/5) | HTTPX 0.29.0 | 16 тестов прошли |
| [6](https://github.com/Kiruha0505/LogVision3D/pull/6) | Uvicorn 0.58.0 | 16 тестов прошли |
| [7](https://github.com/Kiruha0505/LogVision3D/pull/7) | @vitejs/plugin-react 6.4.0 | npm отклонил сочетание с Vite 7. Обновлён вместе с Vite 8 |
| [8](https://github.com/Kiruha0505/LogVision3D/pull/8) | NumPy 2.5.5 | 16 тестов прошли |
| [9](https://github.com/Kiruha0505/LogVision3D/pull/9) | lucide-react 1.96.0 | Сборка прошла |
| [10](https://github.com/Kiruha0505/LogVision3D/pull/10) | pytest 9.2.0 | 16 тестов прошли |
| [11](https://github.com/Kiruha0505/LogVision3D/pull/11) | Three.js и @types/three 0.188.0 | Сборка прошла |
| [12](https://github.com/Kiruha0505/LogVision3D/pull/12) | Vite 8.4.6 | Сборка прошла |

После объединения 11 обновлений все 24 теста прошли локально, в том числе восемь интеграционных. [CI на GitHub](https://github.com/Kiruha0505/LogVision3D/actions/runs/52303348446) также прошёл. В браузере проверены регистрация, отрисовка 3D-карты, журнал и аналитика. В локальном прогоне Starlette предупредил о будущем изменении интерфейса AnyIO.

Обновления объединены в одном наборе зависимостей с общим lock-файлом фронтенда. [Повторить проверки](../CONTRIBUTING.md) · [Результаты CI](https://github.com/Kiruha0505/LogVision3D/actions/workflows/ci.yml).

Результат относится к проверенным сценариям на x86-64 и не гарантирует идентичности кластеров на произвольных данных. При сравнении разных версий используйте одну и ту же обезличенную выборку.
