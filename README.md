# Торговля автозапчастями с подбором по VIN-коду

Учебный консольный проект. Программа находит автомобиль по VIN в демонстрационном каталоге, подбирает подтверждённые совместимые детали, сравнивает складское предложение и предложение поставщика. Версия с PostgreSQL сохраняет заказы и остатки между запусками.

## Состав проекта

| Файл | Назначение |
|---|---|
| `vin_parts.py` | Процедурный прототип на Python с каталогом в памяти |
| `VinParts.java` | Объектно-ориентированный прототип на Java с каталогом в памяти |
| `vin_parts_db.sql` | Схема PostgreSQL и демонстрационные данные |
| `vin_parts_postgres.py` | Версия на Python с хранением каталога и заказов в PostgreSQL |
| `check_vin_parts.py` | Проверки Python и PostgreSQL |
| `requirements.txt` | Закреплённая версия драйвера Psycopg |
| `.gitignore` | Исключения для локальных файлов и результатов запуска |

## Запуск на macOS

Команды выполняются из папки проекта. Нужны Python 3.10 или новее и JDK 11 или новее. Для версии с базой данных используется PostgreSQL 18.

Если этих инструментов ещё нет и установлен Homebrew:

```bash
brew install python openjdk@11 postgresql@18
```

Если Java или утилиты PostgreSQL из Homebrew уже установлены, но терминал их не видит:

```bash
export PATH="$(brew --prefix openjdk@11)/bin:$(brew --prefix postgresql@18)/bin:$PATH"
```

### 1. Python и Java без базы данных

```bash
python3 vin_parts.py --buy O1
python3 check_vin_parts.py

javac -encoding UTF-8 VinParts.java
java VinParts --self-test
java VinParts --buy O1
```

Ожидаемый результат: 22 проверки Python и 19 проверок Java. Учебный заказ O1 оформляется на 3 500 руб. Каталог в этих версиях создаётся заново при каждом запуске.

### 2. Подготовка базы данных

Для локальной установки PostgreSQL 18 через Homebrew:

```bash
brew services start postgresql@18
createdb -h localhost -U "$USER" vin_parts_practice
psql -h localhost -U "$USER" -d vin_parts_practice -v ON_ERROR_STOP=1 -f vin_parts_db.sql

python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

`createdb` выполняется один раз. Для уже созданной базы начните с `psql`. При стандартной инициализации PostgreSQL через Homebrew имя локальной роли совпадает с именем пользователя macOS. Если вы используете существующую установку с другой ролью или портом, передайте соответствующие значения в `-U` и `-p`, а для Python — в `--user` и `--port`. В программе порт по умолчанию — 5432, имя базы — `vin_parts_practice`.

### 3. Демонстрация и проверки с PostgreSQL

```bash
source .venv/bin/activate
python check_vin_parts.py --db --user "$USER"
python vin_parts_postgres.py --user "$USER" --buy O1
python vin_parts_postgres.py --user "$USER" --orders
```

Если локальная роль настроена без пароля, на запрос пароля нажмите Enter. В противном случае введите свой пароль. Проверки должны вывести `Python checks: 22/22 PASS` и `PostgreSQL checks: 14/14 PASS`. После покупки повторный запуск с `--orders` показывает заказ, сохранённый в базе.

В новом каталоге для O1 доступны две единицы. После двух покупок можно продемонстрировать заказ O2 — поставка за три дня. Повторное выполнение SQL-файла сохраняет фактические остатки и имеющиеся заказы.

Проверки PostgreSQL откатывают тестовые операции, а их сводка сохраняется в локальном `validation_results.json`.

## Учебные данные и границы проекта

- `XTA00000000000001` соответствует конфигурации C1, `XTA00000000000002` — C2, `XTA00000000000003` требует уточнения конфигурации.
- Для категории `front-pads` и конфигурации C1 доступны O1 со склада за 3 500 руб. и O2 от поставщика за 3 100 руб.
- Один заказ включает одно предложение с указанным количеством. Проверка VIN опирается на формат и записи демонстрационного каталога. Подключение реального каталога, оплата и доставка находятся за пределами проекта.

## Резервная копия

```bash
pg_dump -h localhost -U "$USER" -d vin_parts_practice -Fc -f vin_parts_practice.dump
createdb -h localhost -U "$USER" vin_parts_restore
pg_restore -h localhost -U "$USER" -d vin_parts_restore vin_parts_practice.dump
```

Восстановление приведено для отдельной новой базы. Приложение по умолчанию использует `vin_parts_practice`.

Условия использования зависимостей доступны на сайтах [Python](https://docs.python.org/3/license.html), [PostgreSQL](https://www.postgresql.org/about/licence/), [Psycopg](https://github.com/psycopg/psycopg/blob/master/LICENSE.txt) и [OpenJDK](https://openjdk.org/legal/gplv2+ce.html).
