# SDK Up4Pay para Django

O pacote `up4pay-sdk` instala a app Django `up4pay` com serviços de cobrança,
modelos, migrações, API HTTP e comandos de gestão.
O identificador Django é `payments`.

## Instalação e desenvolvimento

Na raiz deste projeto do SDK, usa um ambiente Python dedicado.

```powershell
python -m pip install -e .
python -m django test tests --settings=tests.settings --noinput
python -m pip wheel --no-deps . --wheel-dir ./dist
```

Os testes usam SQLite por omissão. Para executar também o teste de
concorrência, instala `psycopg[binary]` no ambiente de testes e configura
`POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST` e
`POSTGRES_PORT` para uma instância de testes.

## Integração num projeto Django

Instala o wheel gerado no ambiente do projeto consumidor.

Adiciona as entradas abaixo ao `INSTALLED_APPS` do projeto Django, mantendo
as que já existirem:

```python
INSTALLED_APPS += [
    "rest_framework",
    "drf_spectacular",
    "up4pay.apps.PaymentsConfig",
]
```

As credenciais do agregador pertencem ao projeto consumidor. Carrega-as dos
segredos do teu ambiente para o `settings.py`. O SDK lê as configurações
Django quando precisa de aceder à Up4Pay.

```python
import os

UP4PAY_BASE_URL = os.environ.get("UP4PAY_BASE_URL", "")
UP4PAY_PUBLIC_KEY = os.environ.get("UP4PAY_PUBLIC_KEY", "")
UP4PAY_SECRET_KEY = os.environ.get("UP4PAY_SECRET_KEY", "")
UP4PAY_BEARER_TOKEN = os.environ.get("UP4PAY_BEARER_TOKEN", "")
UP4PAY_TIMEOUT = 30
PAYMENTS_ENABLED = os.environ.get("PAYMENTS_ENABLED", "").lower() == "true"
```

Usa o par de chaves ou define `UP4PAY_BEARER_TOKEN` como
`chave_publica:segredo`. Guarda as credenciais no backend. Corre
`python manage.py migrate` para criar as tabelas e
`python manage.py check_up4pay` para verificar a ligação via `GET /metodos/`.

## Criar e consultar cobranças em Python

```python
from up4pay.models import PaymentApplication
from up4pay.services import create_charge, reconcile_payments, refresh_charge

# Provisiona o registo local uma vez, por exemplo numa migração de dados.
application, _ = PaymentApplication.objects.get_or_create(
    code="loja", defaults={"name": "Loja"}
)

charge = create_charge(
    application=application.pk,
    referencia="pedido-123",
    msisdn="+258 84 000 0001",
    valor="50.00",
    canal="MPESA",  # Também aceita "EMOLA".
    idempotency_key="loja-pedido-123",
)

# Guarda charge.pk junto do pedido. Consulta o provedor quando necessário.
if charge.provider_reference:
    charge = refresh_charge(charge)

# Num job agendado, percorre as cobranças pendentes com referência Up4Pay.
for updated_charge in reconcile_payments(application="loja", limit=100):
    print(updated_charge.pk, updated_charge.status)
```

Obtém o consentimento do pagador antes de criar a cobrança. Reutiliza a
`idempotency_key` com os mesmos dados ao repetir um pedido. Se o resultado
for incerto, reconcilia a cobrança antes de iniciar uma nova tentativa. Para
consultar o registo local, usa `get_charge(application=application.pk, charge_id=...)`.
Para associar o registo a uma transacção comercial antes do envio, usa
`reserve_charge` e `execute_charge`. O sinal `up4pay.signals.charge_updated`
entrega o identificador `charge_id` após o commit. O receptor deve reler
a cobrança persistida e aplicar o desfecho de forma idempotente, pois
a mesma cobrança pode gerar notificações repetidas.

## API HTTP

As chamadas Python funcionam apenas com o registo local da aplicação e as
credenciais Up4Pay do projeto. A chave `PaymentKey` destina-se à API HTTP
opcional do SDK.

Para expor a API, inclui as rotas no `urls.py` e define a taxa
`payment_api` em `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]` (por exemplo,
`"60/min"`).

```python
from django.urls import include, path

urlpatterns += [
    path("api/v1/payments/", include("up4pay.api.urls")),
]
```

Usa `python manage.py create_payment_application loja` para criar uma
aplicação consumidora. Se o projeto tiver códigos de uso interno, define
`UP4PAY_RESERVED_APPLICATION_CODES` no `settings.py` para bloquear a emissão
e rotação de chaves desses códigos pelo comando. O comando devolve a chave para o cabeçalho
`Authorization: PaymentKey loja.<segredo>`. O endpoint de cobranças
é `/api/v1/payments/cobrancas/`.

O comando `python manage.py reconcile_payments --application loja` actualiza
cobranças pendentes com referência Up4Pay. A app consumidora continua a ser
responsável por aplicar o pagamento à encomenda ou subscrição.
