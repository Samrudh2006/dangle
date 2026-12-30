"""Probe providers with a random unclaimed label and record the real response.

This is the raw material for the fingerprint database: every fingerprint in
dangle/fingerprints.json is written from a response captured here, and
`dangle fingerprints --verify` re-runs the same probe to prove the fingerprint
still matches what the provider sends today.

A random label nobody has registered is not somebody else's resource: one GET to
a name that does not exist is the cheapest safe way to learn what a provider
says when a name is unclaimed.
"""
import json, random, ssl, string, sys, time, urllib.request, urllib.error, hashlib
from concurrent.futures import ThreadPoolExecutor
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import atomic_io  # noqa: E402

UA = "dangle-fingerprint-probe/0.1 (+https://github.com/Samrudh2006/dangle)"
CTX = ssl.create_default_context()

PROVIDERS = [
    ("github-pages", "github.io"),
    ("heroku", "herokuapp.com"),
    ("aws-s3", "s3.amazonaws.com"),
    ("aws-s3-website-us-east-1", "s3-website-us-east-1.amazonaws.com"),
    ("azure-app-service", "azurewebsites.net"),
    ("azure-cloudapp", "cloudapp.azure.com"),
    ("azure-traffic-manager", "trafficmanager.net"),
    ("netlify", "netlify.app"),
    ("vercel", "vercel.app"),
    ("firebase", "web.app"),
    ("firebase-app", "firebaseapp.com"),
    ("surge", "surge.sh"),
    ("bitbucket", "bitbucket.io"),
    ("shopify", "myshopify.com"),
    ("readme", "readme.io"),
    ("ghost", "ghost.io"),
    ("wordpress", "wordpress.com"),
    ("tumblr", "tumblr.com"),
    ("cargocollective", "cargocollective.com"),
    ("pantheon", "pantheonsite.io"),
    ("wpengine", "wpengine.com"),
    ("fastly", "fastly.net"),
    ("cloudfront", "cloudfront.net"),
    ("digitalocean-spaces", "digitaloceanspaces.com"),
    ("digitalocean-app", "ondigitalocean.app"),
    ("fly", "fly.dev"),
    ("render", "onrender.com"),
    ("railway", "up.railway.app"),
    ("statuspage", "statuspage.io"),
    ("helpscout", "helpscoutdocs.com"),
    ("freshdesk", "freshdesk.com"),
    ("zendesk", "zendesk.com"),
    ("intercom", "intercom.help"),
    ("canny", "canny.io"),
    ("discourse", "trydiscourse.com"),
    ("gemfury", "furyns.com"),
    ("hatenablog", "hatenablog.com"),
    ("helpjuice", "helpjuice.com"),
    ("helprace", "helprace.com"),
    ("youtrack", "youtrack.cloud"),
    ("kayako", "kayako.com"),
    ("launchrock", "launchrock.com"),
    ("mashery", "mashery.com"),
    ("pingdom", "pingdom.com"),
    ("smugmug", "smugmug.com"),
    ("strikingly", "strikingly.com"),
    ("thinkific", "thinkific.com"),
    ("tilda", "tilda.ws"),
    ("uberflip", "uberflip.com"),
    ("uservoice", "uservoice.com"),
    ("webflow", "webflow.io"),
    ("wishpond", "wishpond.com"),
    ("wix", "wixsite.com"),
    ("squarespace", "squarespace.com"),
    ("bigcartel", "bigcartel.com"),
    ("simplebooklet", "simplebooklet.com"),
    ("leadpages", "leadpages.co"),
    ("ngrok", "ngrok.io"),
    ("agilecrm", "agilecrm.com"),
    ("anima", "animaapp.io"),
    ("frontify", "frontify.com"),
    ("airee", "airee.ru"),
    ("getresponse", "getresponse.com"),
    ("worksites", "worksites.net"),
    ("zoho-forms", "zohopublic.in"),
    ("unbounce", "unbouncepages.com"),
    ("instapage", "instapage.com"),
    ("teamwork", "teamwork.com"),
    ("jetbrains-space", "jetbrains.space"),
    ("aws-elasticbeanstalk", "elasticbeanstalk.com"),
    ("aws-elb", "elb.amazonaws.com"),
    ("short-io", "short.io"),
    ("bettermode", "bettermode.io"),
    ("tierranet", "tierranet.com"),
    ("brightcove", "brightcove.com"),
]

def label(n=12):
    return "dangle-" + "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(n))

def fetch(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            body = r.read(200000)
            return {"url": url, "status": r.status, "final_url": r.geturl(),
                    "headers": {k.lower(): v for k, v in r.headers.items()},
                    "body": body.decode("utf-8", "replace"), "error": None}
    except urllib.error.HTTPError as e:
        body = e.read(200000)
        return {"url": url, "status": e.code, "final_url": e.geturl(),
                "headers": {k.lower(): v for k, v in e.headers.items()},
                "body": body.decode("utf-8", "replace"), "error": None}
    except Exception as e:
        return {"url": url, "status": None, "final_url": None, "headers": {},
                "body": "", "error": f"{type(e).__name__}: {e}"}

def probe(item):
    name, suffix = item
    lab = label()
    out = {"provider": name, "suffix": suffix, "label": lab, "attempts": []}
    for scheme in ("https", "http"):
        r = fetch(f"{scheme}://{lab}.{suffix}/")
        r["body"] = r["body"][:20000]
        r["body_sha256"] = hashlib.sha256(r["body"].encode()).hexdigest() if r["body"] else None
        out["attempts"].append(r)
        if r["status"] and r["status"] < 500:
            break
    return out

if __name__ == "__main__":
    out_path = sys.argv[1] if len(sys.argv) > 1 else "bench/data/probe.json"
    with ThreadPoolExecutor(max_workers=12) as ex:
        results = list(ex.map(probe, PROVIDERS))
    atomic_io.write_json(out_path, {"probed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                    "user_agent": UA, "results": results}, indent=1)
    for r in results:
        a = r["attempts"][-1]
        body = " ".join(a["body"].split())[:100]
        print(f"{r['provider']:26s} {str(a['status']):>4} {str(a['error'])[:34]:34s} {body}")
