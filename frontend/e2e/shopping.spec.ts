import {test,expect,type Locator} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {openAs,setLanguage} from './session';

for(const language of ['de','en'] as const){
 test(`reviewed shopping, prepared components, stores and inventory in ${language}`,async({page},testInfo)=>{
  test.setTimeout(120_000);const en=language==='en';
  await page.setViewportSize({width:320,height:568});await openAs(page,'shopping-'+language);
  await expect(page.getByRole('link',{name:'Einkauf',exact:true})).toBeVisible();
  if(en)await setLanguage(page,'en');
  const me=await (await page.request.get('/api/v1/me')).json();const root=`/api/v1/households/${me.households[0].id}`;
  const headers={'origin':'http://127.0.0.1:4174','x-csrf-token':me.csrf_token};
  const collection=await (await page.request.get(root+'/recipes')).json();
  const versions:Record<string,string>={};
  for(const card of collection.items){const detail=await (await page.request.get(root+'/recipes/'+card.id)).json();versions[detail.title]=detail.recipe_version_id;}
  const pepperRecipe=collection.items.find((card:{title:string})=>card.title==='Paprika-Testgericht');
  const nutrition=await (await page.request.get(root+'/recipes/'+pepperRecipe.id+'/nutrition')).json();
  for(const [index,line] of nutrition.ingredients.entries())expect((await page.request.put(root+'/recipe-ingredients/'+line.id,{headers,data:{expected_revision:line.revision,state:'raw',edible_g:'100',purchase_qty:'100',purchase_unit:'g',confirmed:true,
   custom_profile:{name:'Synthetic baseline '+index,source:'custom',source_label:'Synthetic baseline',basis_g:'100',kcal:'100',protein_g:'10'}}})).status()).toBe(200);
  await page.reload();await expect(page.locator('.recipe-card').filter({hasText:'Paprika-Testgericht'}).getByTestId('protein-ratio')).toContainText(en?'1.00':'1,00');
  // Weekly planning has its own UI flow; this prerequisite keeps this test focused
  // on the actual new forms rather than duplicating that previously verified flow.
  const draft=await page.request.post(root+'/plans',{headers,data:{week_start:'2027-01-04',meals:[
   {local_date:'2027-01-04',slot:'dinner',production_key:'peppers',recipe_version_id:versions['Paprika-Testgericht'],diners:[{guest_key:'solo',portions:'1'}]},
   {local_date:'2027-01-04',slot:'breakfast',production_key:'sauce-mon',recipe_version_id:versions['Saucen-Testgericht'],diners:[{guest_key:'solo',portions:'0.6'}]},
   {local_date:'2027-01-05',slot:'lunch',production_key:'sauce-tue',recipe_version_id:versions['Saucen-Testgericht'],diners:[{guest_key:'solo',portions:'0.4'}]},
  ]}});expect(draft.status()).toBe(201);const planned=await draft.json();
  expect((await page.request.post(root+'/plans/'+planned.id+'/confirm',{headers,data:{expected_revision:planned.revision}})).status()).toBe(200);
  await page.getByRole('link',{name:en?'Shopping':'Einkauf',exact:true}).click();
  const tab=async(name:string)=>{
    if(name!==(en?'Shopping list':'Einkaufsliste'))await page.locator('.tools-toggle').click();
    await page.getByRole('button',{name,exact:true}).click();
  };
  const options=async()=>{
    if(!await page.locator('.list-options[open]').count())await page.locator('.list-options > summary').click();
  };
  await tab(en?'Review ingredients':'Zutaten zuordnen');
  const purchasePanel=page.locator('.purchases-panel');
  await purchasePanel.locator('details > summary').filter({hasText:en?'Create an ingredient':'Eigene Zutat anlegen'}).click();
  const createIngredient=purchasePanel.getByRole('form',{name:en?'Create an ingredient':'Eigene Zutat anlegen',exact:true});
  async function create(name:string,state:string,category:string){
   await createIngredient.getByLabel(en?'Ingredient name':'Name der Zutat',{exact:true}).fill(name);
   await createIngredient.getByLabel(en?'State':'Zustand',{exact:true}).selectOption(state);
   await createIngredient.getByLabel(en?'Default aisle':'Standardabteilung',{exact:true}).selectOption(category);
   const [response]=await Promise.all([page.waitForResponse(response=>response.url().endsWith('/ingredients')&&response.request().method()==='POST'),createIngredient.getByRole('button',{name:en?'Save':'Speichern',exact:true}).click()]);
   expect(response.status()).toBe(201);const value=await response.json();await expect(createIngredient.getByLabel(en?'Ingredient name':'Name der Zutat',{exact:true})).toHaveValue('');return value.id as string;
  }
  const pepper=await create('Testpaprika','raw','produce');const tomato=await create('Testtomate','raw','produce');const peas=await create('Test-TK-Erbsen','frozen','frozen');
  async function chooseIngredient(form:Locator,id:string,query:string){
   await form.getByLabel(en?'Search your ingredients':'Eigene Zutaten durchsuchen',{exact:true}).fill(query);
   await form.getByRole('button',{name:en?'Search':'Suchen',exact:true}).click();
   const choice=form.getByLabel(en?'Ingredient and state':'Zutat und Zustand',{exact:true});await expect(choice.locator(`option[value="${id}"]`)).toHaveCount(1);await choice.selectOption(id);
  }
  await purchasePanel.getByLabel(en?'Recipe to review':'Rezept für die Zuordnung',{exact:true}).selectOption({label:'Paprika-Testgericht'});
  await expect(purchasePanel.locator('.purchase-line')).toHaveCount(4);
  for(const [index,id,query,amount] of [[0,pepper,'Testpaprika','300'],[1,pepper,'Testpaprika','200'],[2,pepper,'Testpaprika','250'],[3,peas,'Test-TK-Erbsen','100']] as const){
   const row=purchasePanel.locator('.purchase-line').nth(index);await row.locator(':scope > summary').click();const form=row.locator('form');
   await chooseIngredient(form,id,query);
   if(index===0){
    await form.getByLabel(en?'Quantity':'Menge',{exact:true}).fill(en?'300.0001':'300,0001');
    await setLanguage(page,en?'de':'en');
    await expect(form.getByLabel(en?'Menge':'Quantity',{exact:true})).toHaveValue(en?'300,0001':'300.0001');
    await setLanguage(page,language);
   }
   await form.getByLabel(en?'Quantity':'Menge',{exact:true}).fill(amount);
   await form.getByLabel(en?'I reviewed the state, purchase quantity and unit.':'Zustand, Einkaufsmenge und Einheit sind geprüft.',{exact:true}).check();
   await form.getByRole('button',{name:en?'Save mapping':'Zuordnung speichern',exact:true}).click();
   await expect(purchasePanel.locator('.purchase-line').nth(index).locator(':scope > summary')).toContainText(en?'Reviewed':'Geprüft');
  }
  await tab(en?'Components':'Komponenten');
  const componentForm=page.getByRole('form',{name:en?'Create a component recipe':'Komponentenrezeptur anlegen',exact:true});
  await componentForm.getByLabel(en?'Component name':'Name der Komponente',{exact:true}).fill('Test-Sauce');
  await componentForm.getByLabel(en?'Output yield':'Ausbeute',{exact:true}).fill('1000');
  await componentForm.getByLabel(en?'State, cut and seasoning':'Zustand, Schnitt und Würzung',{exact:true}).fill('gekocht, gewürfelt, mild');
  await componentForm.getByLabel(en?'Reviewed storage and capacity':'Geprüfte Lagerung und Kapazität',{exact:true}).fill('Synthetisch geprüfte gemeinsame Vorbereitung');
  const input=componentForm.locator('fieldset').first();await chooseIngredient(input,tomato,'Testtomate');
  await input.getByLabel(en?'Quantity':'Menge',{exact:true}).fill('1200');
  await input.getByLabel(en?'I reviewed this ingredient and purchase quantity.':'Diese Zutat und Einkaufsmenge sind geprüft.',{exact:true}).check();
  await componentForm.getByLabel(en?'I reviewed recipe, preparation, allergens, storage and capacity for shared preparation.':'Rezeptur, Zubereitung, Allergene, Lagerung und Kapazität sind für die gemeinsame Vorbereitung geprüft.',{exact:true}).check();
  const [componentResponse]=await Promise.all([page.waitForResponse(response=>response.url().endsWith('/components')&&response.request().method()==='POST'),componentForm.getByRole('button',{name:en?'Save component recipe':'Rezeptur speichern',exact:true}).click()]);
  expect(componentResponse.status()).toBe(201);const component=await componentResponse.json();
  await tab(en?'Review ingredients':'Zutaten zuordnen');await purchasePanel.getByLabel(en?'Recipe to review':'Rezept für die Zuordnung',{exact:true}).selectOption({label:'Saucen-Testgericht'});
  await expect(purchasePanel.locator('.purchase-line')).toHaveCount(1);const sauceLine=purchasePanel.locator('.purchase-line').first();await sauceLine.locator(':scope > summary').click();
  await sauceLine.getByLabel(en?'Purchase source for this line':'Einkauf für diese Zeile',{exact:true}).selectOption('component');
  await sauceLine.getByLabel(en?'Choose a component recipe':'Komponentenrezeptur auswählen',{exact:true}).selectOption(component.id);
  await sauceLine.getByLabel(en?'Quantity':'Menge',{exact:true}).fill('1000');await sauceLine.getByLabel(en?'I reviewed the state, purchase quantity and unit.':'Zustand, Einkaufsmenge und Einheit sind geprüft.',{exact:true}).check();
  await sauceLine.getByRole('button',{name:en?'Save mapping':'Zuordnung speichern',exact:true}).click();await expect(sauceLine.locator(':scope > summary')).toContainText(en?'Reviewed':'Geprüft');
  await tab(en?'Stock':'Vorräte');const stockPanel=page.getByRole('region',{name:en?'Stock':'Vorräte',exact:true});await stockPanel.locator('details > summary').filter({hasText:en?'Record stock':'Vorrat erfassen'}).click();
  const lotForm=stockPanel.getByRole('form',{name:en?'Record stock':'Vorrat erfassen',exact:true});await chooseIngredient(lotForm,pepper,'Testpaprika');
  await lotForm.getByLabel(en?'Quantity':'Menge',{exact:true}).fill('150');
  await lotForm.getByLabel(en?'Storage and deadline source':'Quelle für Lagerung und Frist',{exact:true}).fill('Synthetische geprüfte Frist');await lotForm.getByLabel(en?'I reviewed the storage conditions and deadline rule.':'Lagerbedingungen und Fristregel sind geprüft.',{exact:true}).check();
  const [stockResponse]=await Promise.all([page.waitForResponse(response=>response.url().endsWith('/lots')&&response.request().method()==='POST'),lotForm.getByRole('button',{name:en?'Save':'Speichern',exact:true}).click()]);expect(stockResponse.status()).toBe(201);
  await tab(en?'Shopping list':'Einkaufsliste');await options();await page.getByRole('button',{name:en?'Recalculate shopping':'Einkauf neu berechnen',exact:true}).click();
  const pepperRow=page.locator('.shopping-item').filter({has:page.getByRole('heading',{name:'Testpaprika',exact:true})});
  await expect(pepperRow).toContainText('750 g');await expect(page.locator('.shopping-conflicts')).toContainText(en?'The use-by policy is unknown. This lot is not deducted.':'Die Verbrauchsfrist ist unbekannt. Diese Charge wird nicht abgezogen.');
  await tab(en?'Stock':'Vorräte');const pepperLot=stockPanel.locator('details.shopping-card').filter({has:page.locator('summary',{hasText:/^Testpaprika ·/})});
  await pepperLot.locator(':scope > summary').click();await pepperLot.locator('details > summary').filter({hasText:en?'Edit stock':'Vorrat bearbeiten'}).click();const editPepper=pepperLot.getByRole('form',{name:new RegExp(en?'^Edit stock:':'^Vorrat bearbeiten:')});
  await editPepper.getByLabel(en?'Use-by policy':'Verbrauchsfrist',{exact:true}).selectOption('exclusive');const deadline=editPepper.getByLabel(en?'Use-by · consumption at this instant is excluded (Europe/Berlin)':'Spätester Verzehr · Zeitpunkt ist ausgeschlossen (Europe/Berlin)',{exact:true});
  await deadline.fill('2027-03-28T02:30');await expect(editPepper.getByRole('alert')).toContainText(en?'This clock time does not exist':'Diese Uhrzeit existiert');
  await deadline.fill('2027-10-31T02:30');const offset=editPepper.getByLabel(en?'This clock time occurs twice · choose the UTC offset':'Diese Uhrzeit kommt zweimal vor · wähle den UTC-Versatz',{exact:true});await expect(offset.locator('option')).toHaveCount(3);await offset.selectOption('2027-10-31T02:30:00+01:00');
  await deadline.fill('2027-01-11T00:00');await expect(editPepper.getByText(en?'Checking this time …':'Zeitpunkt wird geprüft …',{exact:true})).toHaveCount(0);
  await editPepper.getByLabel(en?'I reviewed the storage conditions and deadline rule.':'Lagerbedingungen und Fristregel sind geprüft.',{exact:true}).check();
  const [revisedStock]=await Promise.all([page.waitForResponse(response=>response.url().includes('/lots/')&&response.request().method()==='PUT'),editPepper.getByRole('button',{name:en?'Save':'Speichern',exact:true}).click()]);expect(revisedStock.status()).toBe(200);
  await tab(en?'Shopping list':'Einkaufsliste');await options();await page.getByRole('button',{name:en?'Recalculate shopping':'Einkauf neu berechnen',exact:true}).click();
  await expect(pepperRow).toContainText('600 g');await expect(page.locator('.shopping-section').last().getByRole('heading',{level:3})).toHaveText(en?'Frozen':'Tiefkühlware');
  const tomatoRow=page.locator('.shopping-item').filter({has:page.getByRole('heading',{name:'Testtomate',exact:true})});await expect(tomatoRow).toContainText(en?'1,200 g':'1.200 g');
  await tab(en?'Stores':'Läden');const storePanel=page.getByRole('region',{name:en?'Stores':'Läden',exact:true});
  await storePanel.locator('details > summary').filter({hasText:en?'Create a store':'Laden anlegen'}).click();const storeForm=storePanel.getByRole('form',{name:en?'Create a store':'Laden anlegen',exact:true});
  await storeForm.getByLabel(en?'Store name':'Name des Ladens',{exact:true}).fill('Original-Testmarkt');
  const [storeResponse]=await Promise.all([page.waitForResponse(response=>response.url().endsWith('/stores')&&response.request().method()==='POST'),storeForm.getByRole('button',{name:en?'Save':'Speichern',exact:true}).click()]);expect(storeResponse.status()).toBe(201);const store=await storeResponse.json();
  await storePanel.getByLabel(en?'Edit store profile':'Ladenprofil bearbeiten',{exact:true}).selectOption(store.id);
  await storePanel.locator('details > summary').filter({hasText:en?'Aisle order':'Reihenfolge der Abteilungen'}).click();const route=storePanel.getByRole('form',{name:en?'Aisle order':'Reihenfolge der Abteilungen',exact:true});
  await route.getByRole('button',{name:en?'Add a custom aisle':'Eigene Abteilung ergänzen',exact:true}).click();
  await route.locator('.store-sections > li').last().locator('input').fill('Sonderregal');
  for(let index=0;index<2;index++)await route.getByRole('button',{name:en?'Move Sonderregal up':'Sonderregal nach oben',exact:true}).click();
  await route.getByRole('button',{name:en?'Save store and route':'Laden und Reihenfolge speichern',exact:true}).click();
  await expect(route.locator('.store-sections > li')).toHaveCount(9);
  await chooseIngredient(storePanel,pepper,'Testpaprika');
  const product=storePanel.getByRole('form',{name:en?'Product location and pack size':'Produktplatz und Packungsgröße',exact:true});
  await product.getByLabel(en?'Aisle in this store':'Abteilung in diesem Laden',{exact:true}).selectOption({label:'Sonderregal'});
  await product.getByLabel(en?'Pack size · leave empty for loose goods':'Packungsgröße · leer für lose Ware',{exact:true}).fill('500');
  const [productResponse]=await Promise.all([page.waitForResponse(response=>response.url().includes('/products/')&&response.request().method()==='PUT'),product.getByRole('button',{name:en?'Save product location':'Produktplatz speichern',exact:true}).click()]);expect(productResponse.status()).toBe(200);
  await tab(en?'Shopping list':'Einkaufsliste');await options();await page.getByLabel(en?'Store for this shopping trip':'Laden für diesen Einkauf',{exact:true}).selectOption(store.id);
  await options();await page.getByRole('button',{name:en?'Recalculate shopping':'Einkauf neu berechnen',exact:true}).click();
  await expect(pepperRow.locator('.purchase-amount')).toContainText(en?'1,000 g':'1.000 g');await expect(pepperRow).toContainText('400 g');await expect(pepperRow).toContainText(en?'2 packs':'2 Packungen');
  await expect(page.locator('.shopping-section').filter({has:page.getByRole('heading',{name:'Sonderregal',exact:true})})).toContainText('Testpaprika');
  await tab(en?'Stock':'Vorräte');
  await lotForm.getByLabel(en?'Stock type':'Art des Vorrats',{exact:true}).selectOption('component');
  await lotForm.getByLabel(en?'Choose a component recipe':'Komponentenrezeptur auswählen',{exact:true}).selectOption(component.id);
  await lotForm.getByLabel(en?'Quantity':'Menge',{exact:true}).fill('200');
  await lotForm.getByLabel(en?'Available from (Europe/Berlin)':'Verfügbar ab (Europe/Berlin)',{exact:true}).fill('2027-01-03T19:00');
  await lotForm.getByLabel(en?'Use-by policy':'Verbrauchsfrist',{exact:true}).selectOption('exclusive');
  await lotForm.getByLabel(en?'Use-by · consumption at this instant is excluded (Europe/Berlin)':'Spätester Verzehr · Zeitpunkt ist ausgeschlossen (Europe/Berlin)',{exact:true}).fill('2027-01-06T00:00');
  await lotForm.locator('details > summary').filter({hasText:en?'Preparation and storage history':'Zubereitung und Lagerverlauf'}).click();
  await lotForm.getByLabel(en?'Prepared at (Europe/Berlin)':'Zubereitet am (Europe/Berlin)',{exact:true}).fill('2027-01-03T18:00');
  await lotForm.getByLabel(en?'Cooled at (Europe/Berlin)':'Gekühlt am (Europe/Berlin)',{exact:true}).fill('2027-01-03T18:15');
  await expect(lotForm.getByText(en?'Checking this time …':'Zeitpunkt wird geprüft …',{exact:true})).toHaveCount(0);
  await lotForm.getByLabel(en?'Storage and deadline source':'Quelle für Lagerung und Frist',{exact:true}).fill('Synthetische Chargenfreigabe');await lotForm.getByLabel(en?'I reviewed the storage conditions and deadline rule.':'Lagerbedingungen und Fristregel sind geprüft.',{exact:true}).check();
  const [sauceStockResponse]=await Promise.all([page.waitForResponse(response=>response.url().endsWith('/lots')&&response.request().method()==='POST'),lotForm.getByRole('button',{name:en?'Save':'Speichern',exact:true}).click()]);expect(sauceStockResponse.status()).toBe(201);const sauceStock=await sauceStockResponse.json();
  const sauceLot=stockPanel.locator('details.shopping-card').filter({has:page.locator('summary',{hasText:/^Test-Sauce ·/})});await sauceLot.locator(':scope > summary').click();
  await sauceLot.locator('details > summary').filter({hasText:en?'Reserve for a production':'Für eine Produktion reservieren'}).click();
  const reserve=sauceLot.getByRole('form',{name:new RegExp(en?'^Reserve for a production:':'^Für eine Produktion reservieren:')});
  const tuesday=planned.meals.find((meal:{local_date:string})=>meal.local_date==='2027-01-05').production_id;
  await reserve.getByLabel(en?'Production and first consumption':'Produktion und erster Verzehr',{exact:true}).selectOption(tuesday);
  await reserve.getByLabel(en?'Desired total reservation from this lot':'Gewünschte gesamte Reservierung aus dieser Charge',{exact:true}).fill('200');
  await reserve.getByRole('button',{name:en?'Save reservation':'Reservierung speichern',exact:true}).click();await expect(sauceLot).toContainText(en?'Fixed reservation':'Fest reserviert');
  await tab(en?'Shopping list':'Einkaufsliste');await options();await page.getByRole('button',{name:en?'Recalculate shopping':'Einkauf neu berechnen',exact:true}).click();await expect(tomatoRow).toContainText('960 g');
  const stockState=await (await page.request.get(root+'/lots')).json();const preserved=stockState.find((lot:{id:string})=>lot.id===sauceStock.id);
  expect(new Date(preserved.prepared_at).toISOString()).toBe('2027-01-03T17:00:00.000Z');expect(preserved.reservations[0].production_id).toBe(tuesday);
  const {id:ignoredId,revision:stockRevision,label:ignoredLabel,reserved_qty:ignoredReserved,reservation_unit:ignoredUnit,reservations:ignoredReservations,...stockBody}=preserved;
  const precise=await page.request.put(root+'/lots/'+sauceStock.id,{headers,data:{...stockBody,expected_revision:stockRevision,prepared_at:'2027-01-03T18:00:45.123456+01:00'}});expect(precise.status()).toBe(200);
  await tab(en?'Stock':'Vorräte');await page.getByRole('button',{name:en?'Refresh current data':'Aktuellen Stand laden',exact:true}).click();
  await sauceLot.locator('details > summary').filter({hasText:en?'Edit stock':'Vorrat bearbeiten'}).click();const editSauce=sauceLot.getByRole('form',{name:new RegExp(en?'^Edit stock:':'^Vorrat bearbeiten:')});
  await expect(editSauce.getByLabel(en?'Prepared at (Europe/Berlin)':'Zubereitet am (Europe/Berlin)',{exact:true})).toHaveValue('2027-01-03T18:00:45.123');
  await editSauce.getByLabel(en?'Storage location':'Lagerort',{exact:true}).fill('Geprüftes Testfach');await editSauce.getByLabel(en?'I reviewed the storage conditions and deadline rule.':'Lagerbedingungen und Fristregel sind geprüft.',{exact:true}).check();
  const [preciseResponse]=await Promise.all([page.waitForResponse(response=>response.url().endsWith('/lots/'+sauceStock.id)&&response.request().method()==='PUT'),editSauce.getByRole('button',{name:en?'Save':'Speichern',exact:true}).click()]);expect(preciseResponse.status()).toBe(200);const retainedTime=(await preciseResponse.json()).prepared_at;expect(retainedTime).toMatch(/45\.123456(?:Z|[+-][0-9]{2}:[0-9]{2})$/);expect(new Date(retainedTime).toISOString()).toBe('2027-01-03T17:00:45.123Z');
  await tab(en?'Shopping list':'Einkaufsliste');await options();await page.getByRole('button',{name:en?'Recalculate shopping':'Einkauf neu berechnen',exact:true}).click();await expect(tomatoRow).toContainText('960 g');
  await page.locator('details > summary').filter({hasText:en?'Add an item':'Eintrag ergänzen'}).click();
  const manual=page.getByRole('form',{name:en?'Add an item':'Eintrag ergänzen',exact:true});await manual.getByLabel(en?'Name':'Bezeichnung',{exact:true}).fill('Handnotiz Kaffee');await manual.getByLabel(en?'Quantity':'Menge',{exact:true}).fill('2');
  await manual.getByRole('button',{name:en?'Add an item':'Eintrag ergänzen',exact:true}).click();const manualRow=page.locator('.shopping-item').filter({has:page.getByRole('heading',{name:'Handnotiz Kaffee',exact:true})});await expect(manualRow).toBeVisible();
  await options();await page.getByRole('button',{name:en?'Recalculate shopping':'Einkauf neu berechnen',exact:true}).click();await expect(manualRow).toContainText('Handnotiz Kaffee');await expect(pepperRow).toContainText('600 g');
  await page.locator('details > summary').filter({hasText:en?'Add an item':'Eintrag ergänzen'}).click();
  await page.locator('.list-options > summary').click();
  const before=await (await page.request.get(root+'/plans/'+planned.id+'/shopping')).json();
  await setLanguage(page,en?'de':'en');
  const after=await (await page.request.get(root+'/plans/'+planned.id+'/shopping')).json();expect(after).toEqual(before);
  await setLanguage(page,language);
  for(const size of [{width:320,height:568},{width:390,height:844}]){
   await page.setViewportSize(size);expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);
   expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  }
  await page.screenshot({path:testInfo.outputPath(`shopping-${language}.png`),fullPage:true});
  for(const name of (en?['Review ingredients','Components','Stock','Stores']:['Zutaten zuordnen','Komponenten','Vorräte','Läden'])){
   await tab(name);await page.setViewportSize({width:320,height:568});expect(await page.evaluate(()=>document.querySelector('.app-scroll')!.scrollWidth<=innerWidth)).toBe(true);expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  }
  await page.screenshot({path:testInfo.outputPath(`shopping-setup-${language}.png`),fullPage:true});await tab(en?'Shopping list':'Einkaufsliste');
  await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'});expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await page.screenshot({path:testInfo.outputPath(`shopping-dark-${language}.png`),fullPage:true});
  await page.getByRole('link',{name:en?'Library':'Bibliothek',exact:true}).click();
  await expect(page.locator('.recipe-card').filter({hasText:'Paprika-Testgericht'}).locator('.protein-band')).toHaveCount(0);
 });
}
