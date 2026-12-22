const {chromium}=require('playwright'),assert=require('node:assert/strict')
;(async()=>{
const browser=await chromium.launch({channel:'msedge',timeout:10000})
try{
const p=await browser.newPage({offline:true})
p.setDefaultTimeout(3000)
p.on('pageerror',e=>console.error(e))
await p.goto(require('url').pathToFileURL(__dirname+'/index.html').href)
const click=name=>p.getByRole('button',{name,exact:true}).first().click(),fill=(name,v)=>p.getByLabel(name,{exact:true}).first().fill(v),check=async t=>assert((await p.innerText('body')).includes(t))
for(let i=0;i<10;i++){await click('Create a bot');await fill('name','Demo'+i);await fill('purpose','test');await click('Save draft')}
await click('Invent a Bot');await click('Save draft');await fill('Search','Bram');await fill('Question','Launch?');await click('Audition');await check('I disagree')
await click('Focus Groups');assert(!(await p.innerText('body')).includes('Bram'))
await click('Roster');await click('Promote');await click('Focus Groups');await click('Commission');await p.waitForTimeout(750);await click('Stop');await p.reload();await click('Focus Groups');await check('Stopped')
let before=await p.innerText('main');await p.waitForTimeout(750);assert.equal(await p.innerText('main'),before)
await click('Commission');await p.getByText(/Dissent ┬À Wait/).waitFor({timeout:12000});await p.getByText(/Complete ┬À/).waitFor();await check('Missing first move')
for(let b of await p.getByRole('button',{name:/^Seat /}).allTextContents())await click(b)
await check('Eight seats maximum')
await click('Evidence')
for(let kind of ['chat','transcript']){
await fill('Format',kind);await fill('Correct speaker','A');await fill('Correct speaker','Ben');await fill('Date or timecode','00:03');await fill('Preview and redact','Grant tools?');await p.getByLabel('Permission confirmed').check();await click('Import excerpt');await check('Ben');await click('Remove source');await check('Unsupported')}
await p.getByLabel('Resident').selectOption({label:'Quill'});await click('Correct without strike');await check('Zero strikes')
for(let k of ['one','one','two','three']){
await p.getByLabel('Resident').selectOption({label:'Quill'});await fill('Incident',k);await fill('Evidence','synthetic record');await fill('Right of reply','synthetic response');await fill('Independent reviewer','James');await p.getByLabel(/Reviewer confirms/).check();await click('Uphold incident')}
await p.reload();await click('History');assert.equal((await p.innerText('main')).match(/Quarantine Quill/g).length,1);await click('Roster');await check('Quill ┬À story ┬À quarantine');console.log('PASS')
}finally{await browser.close()}
})()
