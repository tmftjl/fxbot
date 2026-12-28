"""Epic 接口地址、桌面客户端标识与请求常量。"""

ACCOUNT_BASE = "https://account-public-service-prod03.ol.epicgames.com"
TOKEN_URL = ACCOUNT_BASE + "/account/api/oauth/token"
EXCHANGE_URL = ACCOUNT_BASE + "/account/api/oauth/exchange"

# Epic 桌面启动器当前使用的系统浏览器登录客户端（SISU PKCE + DPoP）。
SISU_CLIENT_ID = "c85f4c6238b04d3399bc0080e83b83fc"
SISU_CLIENT_SECRET = "1371757d-23ee-4676-90cc-f6948e98b7ed"
SISU_SCOPES = "basic_profile friends_list country presence"

FREE_GAMES_URL = "https://store-site-backend-static-ipv4.ak.epicgames.com/freeGamesPromotions"
STORE_CONTENT_URL = "https://store-content-ipv4.ak.epicgames.com/api"
STORE_GRAPHQL_URL = "https://store.epicgames.com/graphql"
CATALOG_BASE = "https://catalog-public-service-prod06.ol.epicgames.com"
ENTITLEMENT_BASE = "https://entitlement-public-service-prod08.ol.epicgames.com"
NATIVE_PURCHASE_BASE = "https://purchase-service-prod-public.cdce.live.use1a.on.epicgames.com/purchase"

LAUNCHER_UA = "EpicGamesLauncher/0.135.0+g3516e57"
STOREFRONT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

REDIRECT_PATH = "/launcher/authorized"
AUTH_WINDOW_SECONDS = 900
TOKEN_REFRESH_SKEW_SECONDS = 300
DEFAULT_COUNTRY = "CN"
DEFAULT_LOCALE = "zh-CN"

PUSH_FEATURE = "epic_freebies"
PUSH_HEADER = "[Epic 周免]"
OWNERSHIP_POLL_ATTEMPTS = 8
OWNERSHIP_POLL_INTERVAL = 2.5
RECORD_RETENTION_SECONDS = 7 * 86400
