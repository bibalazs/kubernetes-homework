# kubernetes-homework

**Készítette:** Bakóczai-Ihrig Balázs  
**Neptun-kód / Namespace:** `kp4cgq`  
**Helm chart neve:** `kp4cgqhw`

## 1. Application Overview
Az elkészített alkalmazáskódok a `python-app` és az `nginx` mappákban találhatók.

### Python program (`python-app/`)
Pythonban, a `flask` könyvtár segítségével megírtam a backend alkalmazást a következő endpointokkal:
- `/api/message`
- `/api/info`
- `/api/compute`
- `/health`

A Flask szerver az `5000`-es porton fut. Az alkalmazás az `APP_MODE` környezeti változótól függően két módban működik: `APP_MODE=server` esetén elindítja a backend API-t, míg `APP_MODE=load-generator` esetén a `requests` és `ThreadPoolExecutor` segítségével folyamatosan hívja a backend `/api/compute` végpontját. Ezért ugyan azt a Docker Imaget használják

### Nginx konfig (`nginx/`)
Megcsináltam az `nginx.conf` konfigurációt, amely az `/api/` és a `/health` útvonalakra érkező kéréseket továbbítja a belső `python-backend` Service-nek (`http://python-backend:8080`), a `/` útvonalon pedig az `index.html` oldalt szolgálja ki. A HTML felületről gombokkal közvetlenül meghívhatók a backend végpontjai, és a JSON válaszok is azonnal megjelennek.

## 2. Architecture
```mermaid
flowchart LR
    Browser["Böngésző / HTTP kliens"] -->|:31421 NodePort| FrontendSvc["nginx-frontend Service"]

    subgraph kp4cgq["Namespace: kp4cgq"]
        FrontendSvc --> FrontendDep["nginx-frontend Deployment (1 replika)"]
        NginxCM["nginx-config ConfigMap"] -.-> FrontendDep
        FrontendDep -->|:8080 ClusterIP| BackendSvc["python-backend Service"]
        BackendSvc -->|:5000| BackendDep["python-backend Deployment (2–5 replika)"]
        HPA["python-hpa (50% CPU)"] -.-> BackendDep
        LoadGenCM["load-generator-config ConfigMap"] -.-> LoadGenDep["python-load-generator Deployment (1 replika)"]
        LoadGenDep -->|:8080 ClusterIP| BackendSvc
    end
```

## 3. Docker image creation
A Python image-et GitHub Actions segítségével építem meg `v*.*.*` git tagek pusholásakor, és a GitHub Container Registry-ből (`ghcr.io`) töltöm le a klaszteren. Ehhez létrehoztam a `v1.0.0` (`:1.0`) és a `v2.0.0` (`:2.0`) verziót is. A csomag nyilvánosra van állítva, így a worker node-ok is le tudják húzni. Mivel a backend és a load generator ugyanazt az image-et (`ghcr.io/bibalazs/kubernetes-homework:1.0` / `:2.0`) használja, köztük csak az `APP_MODE` környezeti változó tesz különbséget.

Lokális buildeléshez:
```bash
docker build -t ghcr.io/bibalazs/kubernetes-homework:1.0 ./python-app
```

## 4. Kubernetes deployment
A Kubernetes manifestek a `k8s/` mappában találhatók. Elsőként létrehoztam a saját namespace-emet (`kp4cgq`) és a feladat során végig ebben dolgoztam.

### Nginx konfiguráció (`nginx-frontend`)
Elkészítettem az `nginx-frontend` Deploymentet, amely a hivatalos `nginx` image-et használja a `80`-as porton, a kiírás szerinti CPU (`50m` request / `250m` limit) és memória (`64Mi` request / `128Mi` limit) keretekkel. A `nginx-config` ConfigMap (`k8s/nginx-configmap.yaml`) tartalmazza a `nginx.conf` és az `index.html` tartalmát. A külső elérést az `nginx-frontend` `NodePort` Service biztosítja a `31421`-es porton.

### Python backend konfiguráció (`python-backend`)
A backend a saját GHCR image-et (`ghcr.io/bibalazs/kubernetes-homework:1.0`) futtatja 2 kezdő replikával és `APP_MODE="server"` változóval az `5000`-es konténerporton. Beállítottam a `100m`/`500m` CPU és `128Mi`/`256Mi` memória korlátokat. A hozzá tartozó `python-backend` `ClusterIP` Service a belső `8080`-as portot továbbítja a podok `5000`-es portjára.

### Load generator konfiguráció (`python-load-generator`)
A `python-load-generator` Deployment ugyanazt a Python image-et használja `APP_MODE="load-generator"` módban, `50m`/`200m` CPU és `64Mi`/`128Mi` memória keretekkel. A terhelési paramétereket a `load-generator-config` ConfigMapből kapja meg.

### Telepítési parancsok
```bash
kubectl apply -f k8s/
kubectl get all -n kp4cgq
```

A telepítés után ellenőriztem a futó erőforrásokat a `kp4cgq` namespace-ben (a kezdeti alapértelmezett magas terhelés miatt a HPA itt már 5 replikára skálázta a backendet):

![Kezdeti Kubernetes erőforrások](screenshots/03-initial-resources.png)

## 5. Terhelésgenerálás
A terhelésgenerátor viselkedését a `load-generator-config` ConfigMap (`k8s/load-generator-configmap.yaml`) vezérli, így a Python kód módosítása nélkül tudtam állítani a terhelést:
- `BACKEND_URL`: `http://python-backend:8080` (a backend Service belső DNS neve)
- `REQUEST_INTERVAL`: kérések közti idő másodpercben
- `COMPUTE_DURATION`: egy kérés számítási ideje másodpercben
- `CONCURRENT_REQUESTS`: párhuzamosan indított kérések száma

| Kísérlet | `REQUEST_INTERVAL` | `COMPUTE_DURATION` | `CONCURRENT_REQUESTS` | Megfigyelt hatás |
| --- | :---: | :---: | :---: | --- |
| **Low load** | `"10"` | `"1"` | `"1"` | ~`30%/50%` CPU, a HPA megtartja a minimum `2` replikát |
| **Medium load** | `"6"` | `"1"` | `"1"` | Köztes felskálázás `3` replikára |
| **High load** | `"1"` | `"5"` | `"3"` | `124%–180%/50%` CPU → HPA felskáláz a maximum `5` replikára |

Mivel a ConfigMap értékei környezeti változóként kerülnek a konténerbe, módosítás után újra kell indítani a Deploymentet:
```bash
kubectl apply -f k8s/load-generator-configmap.yaml
kubectl rollout restart deployment/python-load-generator -n kp4cgq
```

### Low load
Alacsony terhelés mellett a két backend pod összesen `61m` (`60m` + `1m`) CPU-t használt, a HPA `30%/50%`-on maradt `2` replikával:

![Alacsony terhelés és HPA](screenshots/04-low-load-hpa.png)

### Medium load
Közepes terhelésnél megfigyelhető volt a köztes skálázás `3` backend podra `34%/50%`-os terhelés mellett:

![Közepes terhelés 3 replikával](screenshots/05-medium-load.png)

### High load
Magas terhelésnél a backend podok CPU-használata podonként `101m–230m` közé ugrott (`124%/50%`), a HPA pedig felskálázott a maximum `5` replikára:

![Magas terhelés és felskálázás 5 replikára](screenshots/06-high-load-scaleup.png)

### Visszaskálázás 
A képen jól látszik a visszaskálázás folyamata: az új `python-load-generator` pod elindult, a régi leáll, és a HPA elkezdte leállítani a felesleges `python-backend` podot (`Terminating`), visszaállítva a replikaszámot a minimum `2` futó backend podra:

![HPA visszaskálázás](screenshots/07-scale-down.png)

### Load generator logok
A `kubectl logs deployment/python-load-generator -n kp4cgq --tail=15` kimenetén látszik, hogy a generátor folyamatosan `OK (200)` válaszokat kap, és a Service szépen elosztja a kéréseket a backend podok között:

![Load generator logok](screenshots/12-loadgen-logs.png)

## 6. Resource-management
A deploymentekhez beállítottam a kért értékeket:

| Komponens | CPU request | CPU limit | Memória request | Memória limit |
| --- | :---: | :---: | :---: | :---: |
| `python-backend` | `100m` | `500m` | `128Mi` | `256Mi` |
| `nginx-frontend` | `50m` | `250m` | `64Mi` | `128Mi` |
| `python-load-generator` | `50m` | `200m` | `64Mi` | `128Mi` |

### Kérdések az erőforrás-kezeléshez
- **1.** A CPU request az a az, amit a Kubernetes ütemezője lefoglal a pod számára a node-on. A limit a felső korlát, amelynél több CPU-t nem használhat a pod.
- **2.** A Linux kernel ütemezője visszafogja. Ilyenkor az alkalmazás tovább fut, csak lassabban válaszol.
- **3.** A konténert leállítják, majd újraindul.
- **4.** A HPA a százalékos CPU-kihasználtságot mindig a beállított request értékhez viszonyítva számolja ki. Ha nincs megadva CPU request, a HPA nem tud százalékot számolni, és nem működik a skálázás.
- **5.** A python-backend, mert az endpoint nehéz számítást végez, míg az Nginx és a load generator nem nehéz feladat.

## 7. HPA 
A `k8s/python-hpa.yaml` fájlban hoztam létre a `python-hpa` a python deploymenthez:
- **Minimum replika:** `2`
- **Maximum replika:** `5`
- **Cél CPU kihasználtság:** `50%`

### Skálázási kísérletek összefoglalása
- **A**
  - **Alacsony terhelés:** A CPU 30%/50% körül maradt, a HPA stabilan 2 replikán tartotta a backendet (`04-low-load-hpa.png`).
- **B**
  - **Közepes terhelés:** A HPA köztes állapotban 3 replikára skálázott (`05-medium-load.png`).
  - **Magas terhelés:** A CPU 124%/50%-ra ugrott, a HPA felment a maximum 5 replikára, és nem lépte túl a korlátot (`06-high-load-scaleup.png`).
- **C**
  - **Visszaskálázás:** A terhelés csökkentése után az 5 perces downscale várakozás után a HPA automatikusan visszavette a replikaszámot 2-re. (`07-scale-down.png`)

### Hogyan függ össze a CPU request, a kihasználtság és a HPA?
A HPA a lekéri a backend podok aktuális CPU-fogyasztását, elosztja a `100m`-es request értékkel, és a következő képlet alapján számolja a kívánt replikaszámot:
$$\text{kívántReplikaSzám} = \lceil \text{jelenlegiReplikaSzám} \times \frac{\text{jelenlegiTerheltésg}}{\text{kívántTerheltség}} \rceil$$
Ha az átlagos kihasználtág tartósan 50% (kívánt terheltség) fölé nő, akkor megnöveli a replikaszámot, ha pedig tartosan alatta van, akkor csökkenti.

## 8. Fault tolerance

### Python backend pod törlése
Töröltem az egyik futó backend podot (`kubectl delete pod python-backend-5d8d5bf878-z7b6h -n kp4cgq`). A ReplicaSet azonnal elindította helyette az új podot. A `curl http://10.254.0.88:31421/api/info` leállás nélkül rögtön az új podtól adott választ:

![Python pod törlése és automatikus pótlása](screenshots/08-fault-tolerance-python.png)

### Nginx frontend pod törlése
Ezután töröltem az egyetlen `nginx-frontend` podot (`kubectl delete pod nginx-frontend-5f889dd8cc-xmgwk -n kp4cgq`). A Kubernetes azonnal létrehozta az új `nginx-frontend-5f889dd8cc-hsvww` podot, és a `curl -I http://10.254.0.88:31421/` rögtön `HTTP/1.1 200 OK` választ adott:

![Nginx pod törlése és automatikus újraindulása](screenshots/09-fault-tolerance-nginx.png)

### Hogyan működik a hibatűrés a Kubernetesben?
- **Deployment:** Leírja a kívánt állapotot (image, probe-ok, erőforrások), és ő kezeli a ReplicaSeteket, a rolling update-et és a rollbacket.
- **ReplicaSet:** Folyamatosan figyeli, hogy a megfelelő egészséges podok száma megegyezik-e a kívánt darabszámmal; ha egy pod leáll vagy törlődik, azonnal indít helyette újat.
- **Service:** Fix belső IP-címet, DNS-nevet és terheléselosztást ad a dinamikusan változó IP-jű podok elé, és csak a `Ready` állapotú podokra küld forgalmat.
- **Miért nem töri el végleg az alkalmazást egy pod törlése?** Mert a ReplicaSet másodperceken belül pótolja a kieső podot, a Service pedig automatikusan frissíti a végpontjait. Több replikánál a kiesés észrevehetetlen (másik pod átveszi a forgalmat), egy replikánál pedig csak pár másodpercig tart (amíg az új pod elindul).
- **Mi történik a HPA replikaszámával Python pod törlésekor?** A HPA kívánt replikaszáma nem csökken le, a ReplicaSet azonnal visszapótolja a hiányzó podot az aktuális célmennyiségre. Ha a törlés miatt a maradék podokon  megugrik a CPU, az legfeljebb növeli a replikaszámot, de nem csökkenti.

## 9. Helm
A teljes alkalmazást becsomagoltam egy újrafelhasználható Helm chartba a `helm/webapp/` mappában (`Chart.yaml` neve: `kp4cgqhw`, verzió: `1.0.0`). Minden beállítás  a `helm/webapp/values.yaml` fájlból vezérelhető a sablonok módosítása nélkül.

Az `nginx-deployment.yaml` és a `load-generator-deployment.yaml` sablonokba bekerült egy `checksum/config` annotáció is, így ha Helm upgrade során megváltozik a ConfigMap tartalma, a Kubernetes automatikusan újraindítja az érintett podot.

A telepítést a gyökérben lévő `deploy.sh` script automatizálja: ellenőrzi a Helm meglétét, lefuttatja a `helm upgrade --install webapp ./helm/webapp --namespace kp4cgq --create-namespace` parancsot, majd kiírja a release státuszát.

### Validálás és telepítés
A `helm lint ./helm/webapp` hibamentesen lefutott (`0 chart(s) failed`), majd a `./deploy.sh` telepítette a `webapp` release-t. Minden pod `1/1 Running` állapotba került, a HPA `38%/50%` mellett `2` replikán futott, a `/api/message` pedig visszaadta a várt JSON választ:

![Helm lint és telepítés](screenshots/13-helm-install.png)

### Konfiguráció módosítása és Helm upgrade
A `helm/webapp/values.yaml` fájlban csökkentettem a load generator terhelését, majd újra lefuttattam a `./deploy.sh` scriptet. A `helm history` alapján a release `REVISION: 2`-re frissült, a `checksum/config` miatt a `python-load-generator` automatikusan új ReplicaSetre váltott, a logban megjelent a ritkább kérésküldés, a HPA pedig `23%/50%` mellett `2` replikán stabilizálódott:

![Helm upgrade 2-es revízióra](screenshots/14-helm-upgrade.png)

### Eltávolítás (`helm uninstall`) és újratelepítés
A `helm uninstall webapp -n kp4cgq` parancs eltávolította a release-t és elindította az összes chart által létrehozott erőforrás (Deploymentek, Service-ek, ConfigMapek, HPA, Podok) törlését. Maga a `kp4cgq` namespace viszont `Active` maradt:

![Helm uninstall ellenőrzése](screenshots/15-helm-uninstall.png)

Ezután a `./deploy.sh` újbóli futtatásával igazoltam, hogy a teljes alkalmazás egyetlen paranccsal újra telepíthető (`REVISION: 1`, lásd a fenti `13-helm-install.png` képet).

## 10. Teszteredmények

### Alap működés és frontend elérése
A saját gépemről SSH porttovábbítással értem el a böngészőben az Nginx frontendet (`http://localhost:8080`):
```bash
ssh -i kulcs.pem -L 8080:10.254.0.88:31421 kube@130.127.132.222
```

A böngészőben betöltött az oldal, és a gombra kattintva megérkezett a Python backend JSON válasza:

![Nginx frontend a böngészőben](screenshots/01-frontend.png)

### Backend végpontok és load balancing
A szerverről teszteltem a `/api/message`, `/api/info` (6 egymást követő hívással), `/api/compute?seconds=3` és `/health` végpontokat. Látszik, hogy a `/api/info` több különböző backend podtól érkezett vissza, a `/api/compute` `3.0` másodperc alatt `27121` prímszámot számolt ki, a `/health` pedig `{"status":"ok"}` választ adott:

![Backend végpontok és load balancing](screenshots/02-backend-info-compute.png)

### Konfiguráció- és alkalmazásfrissítések

#### Nginx ConfigMap (HTML) frissítés
Módosítottam az `index.html` szövegét a `k8s/nginx-configmap.yaml` fájlban, alkalmaztam, majd újraindítottam az Nginx Deploymentet (`kubectl rollout restart deployment/nginx-frontend -n kp4cgq`). A böngészőben megjelent a frissített `Version 2.0 - Nginx Frontend + Python Backend UPDATED` felirat:

![Nginx ConfigMap frissítés](screenshots/10-nginx-configmap-update.png)

#### Python alkalmazás rolling update (`1.0` → `2.0`)
A `v2.0.0` git tag pusholása után a GitHub Actions elkészítette a `:2.0` image-et, amelyet rolling update-tel állítottam be a backend Deploymentre (`kubectl set image`). A frissítés után a `/api/message` már a `"Hello from Python! v2.0"` üzenetet, a `/api/info` pedig a `"version":"2.0"` értéket adta vissza:

![Python backend rolling update v2.0](screenshots/11-python-rolling-update.png)

### Testing of the work

| # | Teszteset | Státusz | Bizonyíték |
| :---: | --- | :---: | --- |
| 1 | Frontend weboldal betöltése (`NodePort 31421` / SSH tunnel) | Sikeres | `01-frontend.png` |
| 2 | `/api/message` elérése Nginx reverse proxyn keresztül | Sikeres | `01-frontend.png`, `02-backend-info-compute.png` |
| 3 | `/api/info` load balancing több backend pod között | Sikeres | `02-backend-info-compute.png` |
| 4 | `/api/compute?seconds=3` prímszám-számítás | Sikeres | `02-backend-info-compute.png` |
| 5 | `/health` végpont ellenőrzése (`200 OK`) | Sikeres | `02-backend-info-compute.png` |
| 6 | Kezdeti erőforrások futása a `kp4cgq` namespace-ben | Sikeres | `03-initial-resources.png` |
| 7 | Alacsony terhelés és `kubectl top pods` mérés | Sikeres | `04-low-load-hpa.png` |
| 8 | Közepes terhelés (köztes felskálázás 4 replikára) | Sikeres | `05-medium-load.png` |
| 9 | Magas terhelés és HPA felskálázás 5 replikára | Sikeres | `06-high-load-scaleup.png` |
| 10 | HPA visszaskálázás 2 replikára | Sikeres | `07-scale-down.png` |
| 11 | Hibatűrés – Python pod törlése és pótlása | Sikeres | `08-fault-tolerance-python.png` |
| 12 | Hibatűrés – Nginx pod törlése és pótlása | Sikeres | `09-fault-tolerance-nginx.png` |
| 13 | Nginx ConfigMap HTML frissítés | Sikeres | `10-nginx-configmap-update.png` |
| 14 | Python alkalmazás rolling update (`1.0` → `2.0`) | Sikeres | `11-python-rolling-update.png`, `12-loadgen-logs.png` |
| 15 | Helm lint, telepítés (`./deploy.sh`) és upgrade (`REVISION: 2`) | Sikeres | `13-helm-install.png`, `14-helm-upgrade.png` |
| 16 | Helm uninstall és tiszta újratelepítés | Sikeres | `15-helm-uninstall.png`, `13-helm-install.png` |