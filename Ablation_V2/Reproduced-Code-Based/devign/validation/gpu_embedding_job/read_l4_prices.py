from pathlib import Path
import json,subprocess,urllib.request,urllib.parse,urllib.error
HERE=Path(__file__).resolve().parent
python=r'C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\platform\bundledpython\python.exe'
entry=r'C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\lib\gcloud.py'
token=subprocess.run([python,entry,'auth','print-access-token','--quiet'],capture_output=True,text=True,check=True).stdout.strip()
next_page='';matches=[]
for page in range(25):
 params={'pageSize':'5000','currencyCode':'USD','fields':'skus(skuId,description,category,serviceRegions,pricingInfo(pricingExpression)),nextPageToken'}
 if next_page:params['pageToken']=next_page
 url='https://cloudbilling.googleapis.com/v1/services/6F81-5844-456A/skus?'+urllib.parse.urlencode(params)
 request=urllib.request.Request(url,headers={'Authorization':'Bearer '+token,'x-goog-user-project':'grace-enhanced'})
 try:
  with urllib.request.urlopen(request,timeout=90) as response:data=json.load(response)
 except urllib.error.HTTPError as exc:
  print('Pricing API unavailable:',exc.code,exc.read().decode()[:1200]);raise SystemExit(1)
 for sku in data.get('skus',[]):
  desc=sku.get('description','')
  if 'europe-west4' in sku.get('serviceRegions',[]) and sku.get('category',{}).get('usageType')=='OnDemand' and ('G2 ' in desc or 'L4' in desc):matches.append(sku)
 print('SKU pages read',page+1,'matches',len(matches),flush=True)
 next_page=data.get('nextPageToken','')
 if not next_page:break
out=HERE/'runtime'/'l4_price_skus.json';out.write_text(json.dumps(matches,indent=2)+'\n',encoding='utf-8')
print(json.dumps(matches,indent=2))
