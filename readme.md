# Exercice 1 — Mettre Alloy en route

## Objectif

L’objectif était de lancer Grafana Alloy avec Docker Compose, en utilisant un pipeline minimal : un receiver OTLP qui reçoit les traces, métriques et logs, puis les envoie vers un exporteur `debug`.

## Fichiers créés

J’ai créé deux fichiers à la racine du projet :

```text
docker-compose.yml
config.alloy
```

## Fichier `config.alloy`

Dans `config.alloy`, j’ai configuré le receiver OTLP sur les ports `4317` et `4318`, puis j’ai relié les trois signaux à l’exporteur debug.

```hcl
otelcol.receiver.otlp "default" {
  grpc {
    endpoint = "0.0.0.0:4317"
  }

  http {
    endpoint = "0.0.0.0:4318"
  }

  output {
    traces  = [otelcol.exporter.debug.default.input]
    metrics = [otelcol.exporter.debug.default.input]
    logs    = [otelcol.exporter.debug.default.input]
  }
}

otelcol.exporter.debug "default" {
  verbosity = "detailed"
}
```

Le `0.0.0.0` permet de rendre les ports accessibles depuis l’hôte.
Le mode `detailed` permet d’afficher plus de détails dans les logs.

## Fichier `docker-compose.yml`

Dans `docker-compose.yml`, j’ai ajouté le service Alloy avec l’image demandée.
J’ai aussi ajouté le flag `--stability.level=experimental`, nécessaire avec cette version.

```yaml
services:
  alloy:
    image: grafana/alloy:v1.5.1
    container_name: alloy
    command:
      - run
      - --server.http.listen-addr=0.0.0.0:12345
      - --stability.level=experimental
      - /etc/alloy/config.alloy
    ports:
      - "4317:4317"
      - "4318:4318"
      - "12345:12345"
    volumes:
      - ./config.alloy:/etc/alloy/config.alloy
```

Les ports utilisés sont :

```text
4317  → OTLP gRPC
4318  → OTLP HTTP
12345 → interface web Alloy
```

## Lancement

J’ai relancé le conteneur proprement avec :

```bash
docker compose down
docker compose up -d
```

Puis j’ai vérifié que le conteneur tournait :

```bash
docker ps
```

## Vérification

J’ai testé l’état d’Alloy avec :

```bash
curl -s http://localhost:12345/-/ready
```

La réponse obtenue était :

```text
Alloy is ready
```

J’ai ensuite ouvert l’interface web :

```text
http://localhost:12345
```

Dans l’onglet **Graph**, les deux composants étaient visibles et reliés :

```text
otelcol.receiver.otlp.default
otelcol.exporter.debug.default
```
# Exercice 2 — Envoyer des données OTLP avec telemetrygen

## Objectif

L’objectif était d’utiliser `telemetrygen` pour envoyer de fausses traces, métriques et logs vers Alloy, puis de vérifier leur réception dans les logs du conteneur Alloy.

## Préparation

Alloy était déjà lancé depuis l’exercice précédent avec le receiver OTLP actif sur le port `4317`.

J’ai utilisé l’image imposée :

```text
ghcr.io/open-telemetry/opentelemetry-collector-contrib/telemetrygen:latest
```

Comme `telemetrygen` doit communiquer avec Alloy via le nom `alloy:4317`, j’ai lancé les commandes sur le même réseau Docker que le conteneur Alloy.

## Envoi de traces

J’ai envoyé 5 traces vers Alloy avec la commande suivante :

```bash
docker run --rm --network exoalloy_default \
  ghcr.io/open-telemetry/opentelemetry-collector-contrib/telemetrygen:latest \
  traces \
  --otlp-endpoint alloy:4317 \
  --otlp-insecure \
  --traces 5
```

Cette commande lance temporairement un conteneur `telemetrygen`, envoie 5 traces en OTLP/gRPC vers Alloy, puis supprime le conteneur automatiquement avec `--rm`.

## Envoi de métriques

J’ai ensuite envoyé des métriques pendant 10 secondes :

```bash
docker run --rm --network exoalloy_default \
  ghcr.io/open-telemetry/opentelemetry-collector-contrib/telemetrygen:latest \
  metrics \
  --otlp-endpoint alloy:4317 \
  --otlp-insecure \
  --duration 10s
```

Les métriques sont envoyées vers le receiver OTLP d’Alloy sur le port `4317`.

## Envoi de logs

Enfin, j’ai envoyé des logs pendant 5 secondes :

```bash
docker run --rm --network exoalloy_default \
  ghcr.io/open-telemetry/opentelemetry-collector-contrib/telemetrygen:latest \
  logs \
  --otlp-endpoint alloy:4317 \
  --otlp-insecure \
  --duration 5s
```

Cette commande permet de générer de faux logs et de les envoyer à Alloy en OTLP/gRPC.

## Vérification

Pour vérifier que les données étaient bien reçues par Alloy, j’ai consulté les logs du conteneur :

```bash
docker compose logs alloy | grep -E "ResourceSpans|ResourceMetrics|ResourceLogs" | head
```

J’ai aussi utilisé la commande suivante pour observer les logs en direct :

```bash
docker compose logs -f alloy
```

Dans les logs Alloy, j’ai retrouvé les trois types de données :

```text
ResourceSpans
ResourceMetrics
ResourceLogs
```

Cela confirme que les traces, les métriques et les logs générés par `telemetrygen` ont bien été reçus par Alloy.
# Exercice 3 — Instrumenter une vraie application avec le SDK OTel

## Objectif

L’objectif était de lancer une application Flask auto-instrumentée avec OpenTelemetry.
L’application envoie ses traces, métriques et logs vers Alloy, sans ajouter OpenTelemetry directement dans le code Python.

## Fichiers créés

J’ai créé trois fichiers pour l’application :

```text
app.py
requirements.txt
Dockerfile
```

J’ai aussi modifié le fichier existant :

```text
docker-compose.yml
```

## Fichier `app.py`

L’application Flask expose un endpoint `/`.
À chaque requête, elle attend un temps aléatoire inférieur à 500 ms, puis retourne soit une réponse `200`, soit une erreur `500`.

```python
from flask import Flask
import random
import time
import logging

app = Flask(__name__)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@app.route("/")
def index():
    delay = random.uniform(0, 0.5)
    time.sleep(delay)

    if random.random() < 0.1:
        logger.error("simulated error")
        return "Erreur simulée", 500

    logger.info("simulated success")
    return "OK", 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
```

Le code applicatif ne contient aucune configuration OpenTelemetry.

## Fichier `requirements.txt`

J’ai ajouté les dépendances nécessaires :

```text
flask
opentelemetry-distro
opentelemetry-exporter-otlp
```

## Fichier `Dockerfile`

L’image est basée sur `python:3.11-slim`.

```dockerfile
FROM python:3.11-slim

WORKDIR /

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN opentelemetry-bootstrap -a install

COPY app.py /app.py

EXPOSE 5000

CMD ["opentelemetry-instrument", "python", "/app.py"]
```

L’application est lancée avec `opentelemetry-instrument`, ce qui permet l’auto-instrumentation au runtime.

## Modification du fichier `docker-compose.yml`

J’ai ajouté le service `demo` dans Docker Compose.
Comme le port `5000` était déjà utilisé sur la machine, j’ai exposé l’application sur le port `5001`.

```yaml
services:
  alloy:
    image: grafana/alloy:v1.5.1
    container_name: alloy
    command:
      - run
      - --server.http.listen-addr=0.0.0.0:12345
      - --stability.level=experimental
      - /etc/alloy/config.alloy
    ports:
      - "4317:4317"
      - "4318:4318"
      - "12345:12345"
    volumes:
      - ./config.alloy:/etc/alloy/config.alloy

  demo:
    build: .
    container_name: demo
    environment:
      OTEL_SERVICE_NAME: demo
      OTEL_EXPORTER_OTLP_ENDPOINT: http://alloy:4318
      OTEL_EXPORTER_OTLP_PROTOCOL: http/protobuf
      OTEL_TRACES_EXPORTER: otlp
      OTEL_METRICS_EXPORTER: otlp
      OTEL_LOGS_EXPORTER: otlp
    ports:
      - "5001:5000"
    depends_on:
      - alloy
```

Les variables `OTEL_*` configurent l’envoi des traces, métriques et logs vers Alloy.

## Lancement

J’ai reconstruit et relancé la stack :

```bash
docker compose down
docker compose up -d --build
```

J’ai vérifié que les conteneurs étaient lancés :

```bash
docker ps
```

Les conteneurs `alloy` et `demo` étaient bien actifs.

## Génération de trafic

J’ai envoyé plusieurs requêtes vers l’application Flask sur le port `5001` :

```bash
for i in $(seq 1 100); do curl -s http://localhost:5001/ >/dev/null; done
```

J’ai utilisé 100 requêtes pour avoir plus de chances de générer des erreurs simulées, puisque l’application retourne environ 10% d’erreurs `500`.

J’ai aussi vérifié les codes HTTP retournés :

```bash
for i in $(seq 1 50); do curl -s -o /dev/null -w "%{http_code}\n" http://localhost:5001/; done
```

Cette commande affichait principalement des réponses `200`, avec quelques réponses `500`.

## Vérification

J’ai vérifié les logs Alloy avec :

```bash
docker compose logs alloy --tail=1000 | grep -E "service.name|GET /|simulated|ERROR|http.server.duration"
```

Dans les logs, j’ai retrouvé le nom du service :

```text
service.name: demo
```

Les requêtes HTTP étaient visibles sous forme de spans :

```text
GET /
```

Les erreurs simulées apparaissaient aussi :

```text
simulated error
```

Les métriques HTTP étaient présentes, notamment :

```text
http.server.duration
```

Cela montre que l’application Flask envoie bien ses traces, métriques et logs vers Alloy grâce à l’auto-instrumentation OpenTelemetry.
# Exercice 4 — Maîtriser la syntaxe Alloy : pipeline, UI, hot reload

## Objectif

L’objectif était de modifier le pipeline Alloy sans redémarrer le conteneur.
J’ai ajouté deux processors entre le receiver OTLP et l’exporteur debug :

```text
attributes → batch → debug
```

Le processor `attributes` ajoute l’attribut `deployment.environment=lab`, puis le processor `batch` regroupe les données avant l’export.

## Modification du fichier `config.alloy`

J’ai remplacé la configuration Alloy par celle-ci :

```hcl
otelcol.receiver.otlp "default" {
  grpc {
    endpoint = "0.0.0.0:4317"
  }

  http {
    endpoint = "0.0.0.0:4318"
  }

  output {
    traces  = [otelcol.processor.attributes.environment.input]
    metrics = [otelcol.processor.attributes.environment.input]
    logs    = [otelcol.processor.attributes.environment.input]
  }
}

otelcol.processor.attributes "environment" {
  action {
    key    = "deployment.environment"
    value  = "lab"
    action = "insert"
  }

  output {
    traces  = [otelcol.processor.batch.default.input]
    metrics = [otelcol.processor.batch.default.input]
    logs    = [otelcol.processor.batch.default.input]
  }
}

otelcol.processor.batch "default" {
  output {
    traces  = [otelcol.exporter.debug.default.input]
    metrics = [otelcol.exporter.debug.default.input]
    logs    = [otelcol.exporter.debug.default.input]
  }
}

otelcol.exporter.debug "default" {
  verbosity = "detailed"
}
```

Les trois signaux passent par la même chaîne :

```text
receiver OTLP → attributes → batch → debug
```

L’action utilisée est bien `insert`, donc l’attribut est ajouté uniquement s’il n’existe pas déjà.

## Rechargement à chaud

J’ai rechargé la configuration Alloy sans redémarrer le conteneur :

```bash
curl -X POST http://localhost:12345/-/reload
```

Aucun `docker restart` ni `docker compose restart` n’a été utilisé.

## Vérification dans l’UI

J’ai ouvert l’interface Alloy :

```text
http://localhost:12345
```

Dans l’onglet **Graph**, le pipeline affichait maintenant les composants suivants :

```text
otelcol.receiver.otlp.default
otelcol.processor.attributes.environment
otelcol.processor.batch.default
otelcol.exporter.debug.default
```

Le graphe montrait bien que les deux processors étaient insérés entre le receiver OTLP et l’exporteur debug.

## Génération de trafic

Comme l’application Flask utilise le port `5001` sur la machine, j’ai généré du trafic avec :

```bash
for i in $(seq 1 20); do curl -s http://localhost:5001/ >/dev/null; done
```

## Vérification dans les logs

J’ai vérifié que le nouvel attribut apparaissait dans les logs Alloy :

```bash
docker compose logs alloy --tail=300 | grep "deployment.environment"
```

Le résultat affichait bien l’attribut ajouté :

```text
deployment.environment: lab
```

Cela confirme que le hot reload a été pris en compte et que les signaux entrants passent bien par les processors avant d’être envoyés vers l’exporteur debug.
# Exercice 5 — Scraper des cibles Prometheus et expédier vers Mimir

## Objectif

L’objectif était de déployer Mimir, node_exporter et Grafana, puis de configurer Alloy pour scraper `node_exporter` toutes les 15 secondes et envoyer les métriques vers Mimir.

## Création des fichiers

J’ai créé le fichier de configuration Mimir :

```bash
touch mimir.yml
```

J’ai créé le dossier de provisioning Grafana :

```bash
mkdir -p grafana/provisioning/datasources
```

Puis j’ai créé le fichier de datasource :

```bash
touch grafana/provisioning/datasources/mimir.yml
```

Les fichiers utilisés sont :

```text
mimir.yml
grafana/provisioning/datasources/mimir.yml
docker-compose.yml
config.alloy
```

## Fichier `mimir.yml`

J’ai configuré Mimir en mode mono-binaire avec stockage filesystem local.
J’ai aussi mis le facteur de réplication à `1`, car Mimir tourne ici avec une seule instance.

```yaml
target: all

multitenancy_enabled: false

server:
  http_listen_port: 9009
  grpc_listen_port: 9095

common:
  storage:
    backend: filesystem
    filesystem:
      dir: /data/mimir

blocks_storage:
  backend: filesystem
  filesystem:
    dir: /data/mimir/blocks
  tsdb:
    dir: /data/mimir/tsdb

compactor:
  data_dir: /data/mimir/compactor

ruler_storage:
  backend: filesystem
  filesystem:
    dir: /data/mimir/rules

ingester:
  ring:
    replication_factor: 1

store_gateway:
  sharding_ring:
    replication_factor: 1
```

## Datasource Grafana

Dans `grafana/provisioning/datasources/mimir.yml`, j’ai ajouté la datasource Mimir :

```yaml
apiVersion: 1

datasources:
  - name: Mimir
    type: prometheus
    access: proxy
    url: http://mimir:9009/prometheus
    isDefault: true
    editable: true
```

Grafana peut ainsi interroger Mimir comme une datasource Prometheus.

## Modification de `config.alloy`

Dans `config.alloy`, j’ai ajouté un scrape Prometheus vers `node_exporter`, puis un `remote_write` vers Mimir.

```hcl
prometheus.scrape "node_exporter" {
  targets = [
    {
      __address__ = "node_exporter:9100",
    },
  ]

  scrape_interval = "15s"
  forward_to = [prometheus.remote_write.mimir.receiver]
}

prometheus.remote_write "mimir" {
  endpoint {
    url = "http://mimir:9009/api/v1/push"
  }
}
```

Alloy récupère les métriques de `node_exporter` toutes les 15 secondes, puis les envoie vers Mimir.

## Modification de `docker-compose.yml`

J’ai ajouté les services `mimir`, `node_exporter` et `grafana` dans la stack existante.

```yaml
services:
  alloy:
    image: grafana/alloy:v1.5.1
    container_name: alloy
    command:
      - run
      - --server.http.listen-addr=0.0.0.0:12345
      - --stability.level=experimental
      - /etc/alloy/config.alloy
    ports:
      - "4317:4317"
      - "4318:4318"
      - "12345:12345"
    volumes:
      - ./config.alloy:/etc/alloy/config.alloy
    depends_on:
      - mimir
      - node_exporter

  mimir:
    image: grafana/mimir:2.14.0
    container_name: mimir
    command:
      - -config.file=/etc/mimir/mimir.yml
    ports:
      - "9009:9009"
    volumes:
      - ./mimir.yml:/etc/mimir/mimir.yml
      - mimir-data:/data/mimir

  node_exporter:
    image: prom/node-exporter:v1.8.2
    container_name: node_exporter
    ports:
      - "9100:9100"

  grafana:
    image: grafana/grafana:11.4.0
    container_name: grafana
    ports:
      - "3000:3000"
    volumes:
      - ./grafana/provisioning:/etc/grafana/provisioning
    depends_on:
      - mimir

  demo:
    build: .
    container_name: demo
    environment:
      OTEL_SERVICE_NAME: demo
      OTEL_EXPORTER_OTLP_ENDPOINT: http://alloy:4318
      OTEL_EXPORTER_OTLP_PROTOCOL: http/protobuf
      OTEL_TRACES_EXPORTER: otlp
      OTEL_METRICS_EXPORTER: otlp
      OTEL_LOGS_EXPORTER: otlp
    ports:
      - "5001:5000"
    depends_on:
      - alloy

volumes:
  mimir-data:
```

## Lancement

J’ai supprimé l’ancien conteneur Grafana qui utilisait déjà le nom `grafana` :

```bash
docker rm -f grafana
```

J’ai ensuite relancé la stack :

```bash
docker compose down
docker compose up -d --build
```

Puis j’ai vérifié les conteneurs :

```bash
docker ps
```

Les conteneurs `alloy`, `mimir`, `node_exporter`, `grafana` et `demo` étaient lancés.

## Vérification avec Mimir

J’ai attendu quelques secondes pour que Mimir soit prêt et qu’Alloy fasse un premier scrape.

Ensuite, j’ai lancé la requête `up` :

```bash
curl -s "http://localhost:9009/prometheus/api/v1/query?query=up" | jq
```

La réponse retournait :

```text
"status": "success"
```

Et la partie `result` contenait une cible scrapée par Alloy.

## Vérification dans Grafana

J’ai ouvert Grafana :

```text
http://localhost:3000
```

Dans **Explore**, j’ai sélectionné la datasource **Mimir**.

J’ai lancé la requête :

```promql
up
```

La requête retournait un résultat, ce qui confirme que `node_exporter` est bien scrapé par Alloy et que les métriques sont envoyées vers Mimir.
# Exercice 6 — Métriques OTel, chaîne de traitement et conversion vers Mimir

## Objectif

L’objectif était de faire passer les métriques OTLP de l’application Flask vers Mimir.
Les traces et les logs continuent d’aller vers l’exporteur `debug`, tandis que les métriques sont enrichies puis converties au format Prometheus avant d’être envoyées vers Mimir.

## Modification de `config.alloy`

J’ai modifié le receiver OTLP pour séparer les signaux :

```hcl
otelcol.receiver.otlp "default" {
  grpc {
    endpoint = "0.0.0.0:4317"
  }

  http {
    endpoint = "0.0.0.0:4318"
  }

  output {
    traces  = [otelcol.exporter.debug.default.input]
    logs    = [otelcol.exporter.debug.default.input]
    metrics = [otelcol.processor.attributes.otel_metrics.input]
  }
}
```

Les traces et les logs partent directement vers l’exporteur `debug`.
Les métriques passent dans un processor `attributes`.

## Ajout des attributs

J’ai ajouté deux attributs aux métriques avant leur conversion en Prometheus :

```hcl
otelcol.processor.attributes "otel_metrics" {
  action {
    key    = "team"
    value  = "platform"
    action = "insert"
  }

  action {
    key    = "deployment.environment"
    value  = "lab"
    action = "insert"
  }

  output {
    metrics = [otelcol.exporter.prometheus.otel_metrics.input]
  }
}
```

L’action utilisée est `insert`, pour ajouter les attributs sans écraser une valeur déjà existante.

## Conversion OTel vers Prometheus

J’ai ajouté un exporteur Prometheus pour convertir les métriques OpenTelemetry en métriques Prometheus :

```hcl
otelcol.exporter.prometheus "otel_metrics" {
  forward_to = [prometheus.remote_write.mimir.receiver]
}
```

Les métriques converties sont ensuite envoyées vers le `remote_write` Mimir.

## Envoi vers Mimir

Le `remote_write` vers Mimir était déjà présent depuis l’exercice précédent :

```hcl
prometheus.remote_write "mimir" {
  endpoint {
    url = "http://mimir:9009/api/v1/push"
  }
}
```

L’URL utilisée correspond à l’endpoint push de Mimir.

## Configuration complète ajoutée dans Alloy

La partie complète pour les métriques OTLP vers Mimir est donc :

```hcl
otelcol.receiver.otlp "default" {
  grpc {
    endpoint = "0.0.0.0:4317"
  }

  http {
    endpoint = "0.0.0.0:4318"
  }

  output {
    traces  = [otelcol.exporter.debug.default.input]
    logs    = [otelcol.exporter.debug.default.input]
    metrics = [otelcol.processor.attributes.otel_metrics.input]
  }
}

otelcol.processor.attributes "otel_metrics" {
  action {
    key    = "team"
    value  = "platform"
    action = "insert"
  }

  action {
    key    = "deployment.environment"
    value  = "lab"
    action = "insert"
  }

  output {
    metrics = [otelcol.exporter.prometheus.otel_metrics.input]
  }
}

otelcol.exporter.prometheus "otel_metrics" {
  forward_to = [prometheus.remote_write.mimir.receiver]
}

prometheus.remote_write "mimir" {
  endpoint {
    url = "http://mimir:9009/api/v1/push"
  }
}

otelcol.exporter.debug "default" {
  verbosity = "detailed"
}
```

## Rechargement de la configuration

J’ai rechargé Alloy à chaud avec :

```bash
curl -X POST http://localhost:12345/-/reload
```

La commande a retourné :

```text
config reloaded
```

## Génération de trafic

J’ai généré du trafic sur l’application Flask exposée sur le port `5001` :

```bash
for i in $(seq 1 50); do curl -s http://localhost:5001/ >/dev/null; done
```

Cela a permis à l’application d’émettre des métriques HTTP vers Alloy.

## Recherche du nom réel de la métrique

La métrique donnée dans l’énoncé, `http_server_duration_count`, n’était pas présente sous ce nom dans mon environnement.
J’ai donc listé les métriques disponibles contenant `http` :

```bash
curl -s "http://localhost:9009/prometheus/api/v1/label/__name__/values" | jq | grep http
```

Le nom réel de la métrique était :

```text
http_server_duration_milliseconds_count
```

## Vérification dans Mimir

J’ai vérifié la présence de la métrique applicative avec :

```bash
curl -s "http://localhost:9009/prometheus/api/v1/query?query=http_server_duration_milliseconds_count" | jq
```

Puis j’ai vérifié les labels ajoutés :

```bash
curl -s "http://localhost:9009/prometheus/api/v1/query?query=http_server_duration_milliseconds_count" | jq | grep -E "team|deployment_environment|service_name"
```

Le résultat contenait bien les labels :

```text
team="platform"
deployment_environment="lab"
service_name="demo"
```

Le champ `deployment.environment` a été converti en label Prometheus sous la forme :

```text
deployment_environment
```

## Vérification dans Grafana

Dans Grafana, j’ai ouvert :

```text
http://localhost:3000
```

Dans **Explore**, avec la datasource **Mimir**, j’ai lancé la requête :

```promql
http_server_duration_milliseconds_count
```

Les métriques de l’application étaient visibles avec les labels ajoutés `team="platform"` et `deployment_environment="lab"`.

## Bonus clustering

Le bonus clustering n’a pas été réalisé ici, car il est demandé avec Kubernetes et un controller Alloy en `StatefulSet`.
Dans cette stack Docker Compose, je suis resté sur une seule instance Alloy.
# Exercice 7 — Expédier les logs de conteneurs vers Loki

## Objectif

L’objectif était de déployer Loki, d’ajouter une datasource Loki dans Grafana, puis de configurer Alloy pour lire les logs des conteneurs Docker et les envoyer vers Loki.

## Création des fichiers

J’ai créé le fichier de configuration Loki :

```bash
touch loki.yml
```

J’ai aussi créé le fichier de datasource Loki pour Grafana :

```bash
mkdir -p grafana/provisioning/datasources
touch grafana/provisioning/datasources/loki.yml
```

Les fichiers utilisés pour cet exercice sont :

```text
loki.yml
grafana/provisioning/datasources/loki.yml
docker-compose.yml
config.alloy
```

## Fichier `loki.yml`

Dans `loki.yml`, j’ai configuré Loki en mode mono-binaire, avec stockage local filesystem et sans authentification.

```yaml
auth_enabled: false

server:
  http_listen_port: 3100

common:
  path_prefix: /loki
  storage:
    filesystem:
      chunks_directory: /loki/chunks
      rules_directory: /loki/rules
  replication_factor: 1
  ring:
    kvstore:
      store: inmemory

schema_config:
  configs:
    - from: 2024-01-01
      store: tsdb
      object_store: filesystem
      schema: v13
      index:
        prefix: index_
        period: 24h

limits_config:
  allow_structured_metadata: false
```

Loki est configuré avec `auth_enabled: false`, comme demandé dans l’exercice.
Le schema utilisé est bien en version `v13`.

## Datasource Loki dans Grafana

Dans `grafana/provisioning/datasources/loki.yml`, j’ai ajouté la datasource Loki :

```yaml
apiVersion: 1

datasources:
  - name: Loki
    type: loki
    access: proxy
    url: http://loki:3100
    editable: true
```

Cette datasource permet d’utiliser Loki directement dans Grafana Explore.

## Modification de l’application

J’ai utilisé le service applicatif `app`, afin que le label Docker Compose soit bien :

```text
service="app"
```

Dans `app.py`, les logs contiennent le mot `request`, ce qui permet de tester la requête demandée dans Grafana.

```python
from flask import Flask
import random
import time
import logging

app = Flask(__name__)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@app.route("/")
def index():
    delay = random.uniform(0, 0.5)
    time.sleep(delay)

    if random.random() < 0.1:
        logger.error("request simulated error")
        return "Erreur simulée", 500

    logger.info("request simulated success")
    return "OK", 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
```

## Fichier `docker-compose.yml`

J’ai ajouté Loki à la stack et j’ai monté le socket Docker dans Alloy pour lui permettre de lire les logs des conteneurs.

```yaml
services:
  alloy:
    image: grafana/alloy:v1.5.1
    container_name: alloy
    command:
      - run
      - --server.http.listen-addr=0.0.0.0:12345
      - --stability.level=experimental
      - /etc/alloy/config.alloy
    ports:
      - "4317:4317"
      - "4318:4318"
      - "12345:12345"
    volumes:
      - ./config.alloy:/etc/alloy/config.alloy
      - /var/run/docker.sock:/var/run/docker.sock:ro
    depends_on:
      - mimir
      - node_exporter
      - loki

  app:
    build: .
    container_name: app
    environment:
      OTEL_SERVICE_NAME: app
      OTEL_EXPORTER_OTLP_ENDPOINT: http://alloy:4318
      OTEL_EXPORTER_OTLP_PROTOCOL: http/protobuf
      OTEL_TRACES_EXPORTER: otlp
      OTEL_METRICS_EXPORTER: otlp
      OTEL_LOGS_EXPORTER: otlp
      OTEL_METRIC_EXPORT_INTERVAL: 5000
    ports:
      - "5001:5000"
    depends_on:
      - alloy

  mimir:
    image: grafana/mimir:2.14.0
    container_name: mimir
    command:
      - -config.file=/etc/mimir/mimir.yml
    ports:
      - "9009:9009"
    volumes:
      - ./mimir.yml:/etc/mimir/mimir.yml
      - mimir-data:/data/mimir

  node_exporter:
    image: prom/node-exporter:v1.8.2
    container_name: node_exporter
    ports:
      - "9100:9100"

  loki:
    image: grafana/loki:3.3.0
    container_name: loki
    command:
      - -config.file=/etc/loki/loki.yml
    ports:
      - "3100:3100"
    volumes:
      - ./loki.yml:/etc/loki/loki.yml
      - loki-data:/loki

  grafana:
    image: grafana/grafana:11.4.0
    container_name: grafana
    ports:
      - "3000:3000"
    volumes:
      - ./grafana/provisioning:/etc/grafana/provisioning
    depends_on:
      - mimir
      - loki

volumes:
  mimir-data:
  loki-data:
```

Le service Flask est exposé sur le port `5001`, car le port `5000` était déjà utilisé sur la machine.

## Configuration Loki dans `config.alloy`

Dans `config.alloy`, j’ai ajouté la configuration suivante pour la collecte des logs Docker :

```hcl
discovery.docker "containers" {
  host = "unix:///var/run/docker.sock"
}

discovery.relabel "docker_logs" {
  targets = discovery.docker.containers.targets

  rule {
    source_labels = ["__meta_docker_container_label_com_docker_compose_service"]
    target_label  = "service"
  }

  rule {
    source_labels = ["__meta_docker_container_name"]
    target_label  = "container"
  }
}

loki.source.docker "containers" {
  host       = "unix:///var/run/docker.sock"
  targets    = discovery.relabel.docker_logs.output
  forward_to = [loki.process.docker_logs.receiver]
}

loki.process "docker_logs" {
  stage.match {
    selector = "{service=\"app\"}"

    stage.regex {
      expression = ".*(?P<level>INFO|ERROR|WARN).*"
    }

    stage.labels {
      values = {
        level = "",
      }
    }
  }

  forward_to = [loki.write.default.receiver]
}

loki.write "default" {
  endpoint {
    url = "http://loki:3100/loki/api/v1/push"
  }
}
```

Alloy découvre les conteneurs Docker avec `discovery.docker`.
Le label Docker Compose `__meta_docker_container_label_com_docker_compose_service` est récupéré et transformé en label `service`.

Le pipeline `stage.match` applique l’extraction du niveau uniquement aux logs du service :

```logql
{service="app"}
```

Le niveau `INFO`, `ERROR` ou `WARN` est extrait avec `stage.regex`, puis ajouté comme label `level`.

## Lancement

J’ai relancé la stack :

```bash
docker compose down
docker compose up -d --build
```

J’ai ensuite vérifié qu’Alloy était prêt :

```bash
curl -s http://localhost:12345/-/ready
```

La commande a retourné :

```text
Alloy is ready
```

J’ai aussi vérifié que Loki répondait :

```bash
curl -s http://localhost:3100/ready
```

## Génération de logs

J’ai généré du trafic vers l’application :

```bash
for i in $(seq 1 50); do curl -s http://localhost:5001/ >/dev/null; done
sleep 5
```

Cette commande produit des logs dans le conteneur `app`.

## Vérification côté Loki

J’ai vérifié que Loki recevait bien les labels :

```bash
curl -G -s "http://localhost:3100/loki/api/v1/label/service/values" | jq
```

La réponse contenait bien les services envoyés par Alloy, dont :

```json
"app"
```

## Vérification dans Grafana

J’ai ouvert Grafana :

```text
http://localhost:3000
```

Dans **Explore**, j’ai sélectionné la datasource **Loki**.

J’ai lancé la requête :

```logql
{service="app"}
```

Puis la requête demandée dans l’exercice :

```logql
{service="app"} |= "request"
```

Les logs de l’application apparaissaient bien dans Grafana. Le label `level` était ajouté sur les logs du service `app` contenant `INFO`, `ERROR` ou `WARN`.
# Exercice 8 — Logs OTLP avec routage multi-tenant

## Objectif

L’objectif était d’envoyer les logs OTLP de deux applications différentes vers Loki, dans deux tenants séparés.

J’ai utilisé trois tenants :

```text
team-demo
team-payments
default
```

Les logs de l’application `demo` sont envoyés dans le tenant `team-demo`.
Les logs de l’application `payments` sont envoyés dans le tenant `team-payments`.
Les logs qui ne correspondent pas à ces deux services partent dans le tenant `default`.

## Modification de `loki.yml`

J’ai activé le multi-tenant dans Loki en passant `auth_enabled` à `true`.

```yaml
auth_enabled: true

server:
  http_listen_port: 3100

common:
  path_prefix: /loki
  storage:
    filesystem:
      chunks_directory: /loki/chunks
      rules_directory: /loki/rules
  replication_factor: 1
  ring:
    kvstore:
      store: inmemory

schema_config:
  configs:
    - from: 2024-01-01
      store: tsdb
      object_store: filesystem
      schema: v13
      index:
        prefix: index_
        period: 24h

limits_config:
  allow_structured_metadata: true
```

Le paramètre `auth_enabled: true` oblige maintenant les requêtes vers Loki à préciser un tenant avec le header `X-Scope-OrgID`.

J’ai aussi mis `allow_structured_metadata: true`, car les logs sont envoyés en OTLP vers Loki.

## Configuration des datasources Grafana

J’ai configuré deux datasources Loki dans Grafana, une par tenant.

Fichier utilisé :

```text
grafana/provisioning/datasources/loki.yml
```

Contenu du fichier :

```yaml
apiVersion: 1

datasources:
  - name: Loki - team-demo
    type: loki
    access: proxy
    url: http://loki:3100
    editable: true
    jsonData:
      httpHeaderName1: X-Scope-OrgID
    secureJsonData:
      httpHeaderValue1: team-demo

  - name: Loki - team-payments
    type: loki
    access: proxy
    url: http://loki:3100
    editable: true
    jsonData:
      httpHeaderName1: X-Scope-OrgID
    secureJsonData:
      httpHeaderValue1: team-payments
```

Chaque datasource pointe vers le même Loki, mais avec un tenant différent.

## Modification de `docker-compose.yml`

J’ai gardé l’application principale avec le nom de service OpenTelemetry `demo`.

J’ai ajouté une deuxième application `app2`, avec le nom de service OpenTelemetry `payments`.

```yaml
services:
  alloy:
    image: grafana/alloy:v1.5.1
    container_name: alloy
    command:
      - run
      - --server.http.listen-addr=0.0.0.0:12345
      - --stability.level=experimental
      - /etc/alloy/config.alloy
    ports:
      - "4317:4317"
      - "4318:4318"
      - "12345:12345"
    volumes:
      - ./config.alloy:/etc/alloy/config.alloy
      - /var/run/docker.sock:/var/run/docker.sock:ro
    depends_on:
      - mimir
      - node_exporter
      - loki

  app:
    build: .
    container_name: app
    environment:
      OTEL_SERVICE_NAME: demo
      OTEL_EXPORTER_OTLP_ENDPOINT: http://alloy:4318
      OTEL_EXPORTER_OTLP_PROTOCOL: http/protobuf
      OTEL_TRACES_EXPORTER: otlp
      OTEL_METRICS_EXPORTER: otlp
      OTEL_LOGS_EXPORTER: otlp
      OTEL_METRIC_EXPORT_INTERVAL: 5000
    ports:
      - "5001:5000"
    depends_on:
      - alloy

  app2:
    build: .
    container_name: app2
    environment:
      OTEL_SERVICE_NAME: payments
      OTEL_EXPORTER_OTLP_ENDPOINT: http://alloy:4318
      OTEL_EXPORTER_OTLP_PROTOCOL: http/protobuf
      OTEL_TRACES_EXPORTER: otlp
      OTEL_METRICS_EXPORTER: otlp
      OTEL_LOGS_EXPORTER: otlp
      OTEL_METRIC_EXPORT_INTERVAL: 5000
    ports:
      - "5002:5000"
    depends_on:
      - alloy

  mimir:
    image: grafana/mimir:2.14.0
    container_name: mimir
    command:
      - -config.file=/etc/mimir/mimir.yml
    ports:
      - "9009:9009"
    volumes:
      - ./mimir.yml:/etc/mimir/mimir.yml
      - mimir-data:/data/mimir

  node_exporter:
    image: prom/node-exporter:v1.8.2
    container_name: node_exporter
    ports:
      - "9100:9100"

  loki:
    image: grafana/loki:3.3.0
    container_name: loki
    command:
      - -config.file=/etc/loki/loki.yml
    ports:
      - "3100:3100"
    volumes:
      - ./loki.yml:/etc/loki/loki.yml
      - loki-data:/loki

  grafana:
    image: grafana/grafana:11.4.0
    container_name: grafana
    ports:
      - "3000:3000"
    volumes:
      - ./grafana/provisioning:/etc/grafana/provisioning
    depends_on:
      - mimir
      - loki

volumes:
  mimir-data:
  loki-data:
```

L’application `app` est accessible sur le port `5001`.
L’application `app2` est accessible sur le port `5002`.

## Configuration Alloy

Dans `config.alloy`, j’ai routé les logs OTLP en fonction de l’attribut de resource `service.name`.

Les traces restent envoyées vers l’exporteur `debug`.
Les métriques gardent le traitement précédent vers Mimir.
Les logs sont envoyés vers Loki en OTLP HTTP, avec un tenant différent selon le service.

```hcl
otelcol.receiver.otlp "default" {
  grpc {
    endpoint = "0.0.0.0:4317"
  }

  http {
    endpoint = "0.0.0.0:4318"
  }

  output {
    traces  = [otelcol.exporter.debug.default.input]
    metrics = [otelcol.processor.attributes.otel_metrics.input]

    logs = [
      otelcol.processor.filter.logs_demo.input,
      otelcol.processor.filter.logs_payments.input,
      otelcol.processor.filter.logs_default.input,
    ]
  }
}

otelcol.processor.filter "logs_demo" {
  error_mode = "ignore"

  logs {
    log_record = [
      `resource.attributes["service.name"] != "demo"`,
    ]
  }

  output {
    logs = [otelcol.exporter.otlphttp.loki_demo.input]
  }
}

otelcol.processor.filter "logs_payments" {
  error_mode = "ignore"

  logs {
    log_record = [
      `resource.attributes["service.name"] != "payments"`,
    ]
  }

  output {
    logs = [otelcol.exporter.otlphttp.loki_payments.input]
  }
}

otelcol.processor.filter "logs_default" {
  error_mode = "ignore"

  logs {
    log_record = [
      `resource.attributes["service.name"] == "demo" or resource.attributes["service.name"] == "payments"`,
    ]
  }

  output {
    logs = [otelcol.exporter.otlphttp.loki_default.input]
  }
}

otelcol.auth.headers "tenant_demo" {
  header {
    key   = "X-Scope-OrgID"
    value = "team-demo"
  }
}

otelcol.auth.headers "tenant_payments" {
  header {
    key   = "X-Scope-OrgID"
    value = "team-payments"
  }
}

otelcol.auth.headers "tenant_default" {
  header {
    key   = "X-Scope-OrgID"
    value = "default"
  }
}

otelcol.exporter.otlphttp "loki_demo" {
  client {
    endpoint = "http://loki:3100/otlp"
    auth     = otelcol.auth.headers.tenant_demo.handler
  }
}

otelcol.exporter.otlphttp "loki_payments" {
  client {
    endpoint = "http://loki:3100/otlp"
    auth     = otelcol.auth.headers.tenant_payments.handler
  }
}

otelcol.exporter.otlphttp "loki_default" {
  client {
    endpoint = "http://loki:3100/otlp"
    auth     = otelcol.auth.headers.tenant_default.handler
  }
}

otelcol.processor.attributes "otel_metrics" {
  action {
    key    = "team"
    value  = "platform"
    action = "insert"
  }

  action {
    key    = "deployment.environment"
    value  = "lab"
    action = "insert"
  }

  output {
    metrics = [otelcol.exporter.prometheus.otel_metrics.input]
  }
}

otelcol.exporter.prometheus "otel_metrics" {
  forward_to = [prometheus.remote_write.mimir.receiver]
}

prometheus.scrape "node_exporter" {
  targets = [
    {
      __address__ = "node_exporter:9100",
    },
  ]

  scrape_interval = "15s"
  forward_to = [prometheus.remote_write.mimir.receiver]
}

prometheus.remote_write "mimir" {
  endpoint {
    url = "http://mimir:9009/api/v1/push"
  }
}

otelcol.exporter.debug "default" {
  verbosity = "detailed"
}
```

Le routage est fait sur `service.name` :

```text
service.name = demo      → team-demo
service.name = payments  → team-payments
autres valeurs           → default
```

Chaque exporteur OTLP HTTP utilise le même endpoint Loki :

```text
http://loki:3100/otlp
```

Mais avec un header `X-Scope-OrgID` différent.

## Lancement

J’ai relancé la stack :

```bash
docker compose down
docker compose up -d --build
```

J’ai vérifié qu’Alloy était prêt :

```bash
curl -s http://localhost:12345/-/ready
```

La réponse attendue est :

```text
Alloy is ready
```

## Vérification du multi-tenant Loki

J’ai d’abord vérifié que Loki refusait les requêtes sans tenant :

```bash
curl -s http://localhost:3100/loki/api/v1/labels
```

Comme `auth_enabled` est activé, Loki retourne une erreur indiquant qu’il manque l’organisation, par exemple :

```text
no org id
```

## Génération de logs

J’ai généré du trafic sur les deux applications :

```bash
for i in $(seq 1 50); do curl -s http://localhost:5001/ >/dev/null; done
for i in $(seq 1 50); do curl -s http://localhost:5002/ >/dev/null; done
sleep 5
```

Les deux applications ont alors envoyé leurs logs OTLP vers Alloy.

## Vérification du tenant `team-demo`

J’ai vérifié les valeurs du label `service_name` pour le tenant `team-demo` :

```bash
curl -s -H "X-Scope-OrgID: team-demo" \
  "http://localhost:3100/loki/api/v1/label/service_name/values" | jq
```

Le tenant `team-demo` voyait uniquement le service :

```json
[
  "demo"
]
```

## Vérification du tenant `team-payments`

J’ai ensuite vérifié le tenant `team-payments` :

```bash
curl -s -H "X-Scope-OrgID: team-payments" \
  "http://localhost:3100/loki/api/v1/label/service_name/values" | jq
```

Le tenant `team-payments` voyait uniquement le service :

```json
[
  "payments"
]
```

## Vérification dans Grafana

J’ai ouvert Grafana :

```text
http://localhost:3000
```

Dans **Explore**, j’ai sélectionné la datasource :

```text
Loki - team-demo
```

Puis j’ai lancé :

```logql
{service_name="demo"}
```

Les logs du service `demo` étaient visibles.

Ensuite, j’ai sélectionné la datasource :

```text
Loki - team-payments
```

Puis j’ai lancé :

```logql
{service_name="payments"}
```

Les logs du service `payments` étaient visibles.

Chaque datasource affiche seulement les logs de son propre tenant, ce qui confirme l’isolation entre `team-demo` et `team-payments`.
