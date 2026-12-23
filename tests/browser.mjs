// Optional desktop and narrow-screen drill. Chrome DevTools over pipes, no debug port.
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {accessSync, constants, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {resolve} from 'node:path'
import {createInterface} from 'node:readline'
import {setTimeout as delay} from 'node:timers/promises'

const chrome = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const binary = resolve('marrow')
for (const program of [chrome,binary]) accessSync(program,constants.X_OK)
const tmp = mkdtempSync(tmpdir()+'/marrow-browser-'), home = tmp+'/history'
const screenshots = process.argv[2]
const write = (name, data) => writeFileSync(home+'/'+name, JSON.stringify(data))

function fixture() {
  mkdirSync(home,{mode:0o700})
  for (const name of ['container','ssh']) writeFileSync(tmp+'/'+name, '#!/bin/sh\n: > "$MARROW_HOME/contact"\nexit 1\n', {mode:0o700})
  const members = ['forge','atlas','relay','quartz','bench'].map((alias,i)=>({
    alias, target:(i===3?'ssh:':'container:')+alias, identity:String(i+1).repeat(48), drained:false, limit:2
  }))
  const nodes = members.map((member,i)=>{
    if (i===3) return {member, reason:'unavailable'}
    const used = [174,430,1016,0,29][i], held = [24,48,0,0,0][i], MiB = 1048576
    const storage = {version:1, budget_bytes:1024*MiB, charged_bytes:used*MiB, reserved_bytes:held*MiB, remaining_bytes:(1024-used-held)*MiB}
    const offer = {host:member.alias, identity:member.identity, cpus:8, ceiling:4, active:[1,3,0,0,0][i],
      capabilities:['linux','arm64','tool:sh'], storage, executable:true}
    return {member,offer,slots:2,reason:['eligible','full','storage_limit','','eligible'][i]}
  })
  write('inventory.json',{version:1,observed_ms:Date.now()-720000,nodes})
  mkdirSync(home+'/placements')
  const plan = {version:1,selected:members[4],policy:'spread',requirements:[],workspace:{version:1,inputs:[],outputs:[]},candidates:nodes}
  for (const [i,name] of ['Index fixtures','Compile preview'].entries()) {
    const stamp = (Date.now()-i*1000)+'000000', id=stamp+'-14', remote=stamp+'-15'
    write('placements/'+remote+'.json',{version:2,id:remote,program:'true',name,plan,acknowledged:!!i,dispatch:'a'.repeat(48)})
    mkdirSync(home+'/'+id)
    write(id+'/attempt.json',{version:3,program:'true',name,events:['Start',i?'Succeed':'Fail'],code:i?0:125,issue:i?'':'log_limit'})
    writeFileSync(home+'/'+id+'/output','<b>not markup</b>\n')
  }
  members[4].drained = true
  write('fleet.json',{version:1,members})
}

// NUL-delimited CDP messages. Never log envelopes, URLs, browser output or tokens.
async function drill(browser, link) {
  let id=0, buffer='', sessionId
  const pending = new Map()
  const disconnected = () => {
    for (const done of pending.values()) done({error:true})
    pending.clear()
  }
  browser.stdio[3].on('error',disconnected)
  browser.stdio[4].on('end',disconnected).setEncoding('utf8').on('data',chunk=>{
    const messages=(buffer+chunk).split('\0'); buffer=messages.pop()
    for (const raw of messages) {
      const message=JSON.parse(raw)
      if (message.id) { pending.get(message.id)(message); pending.delete(message.id) }
    }
  })
  async function send(method, params={}) {
    const reply = new Promise(done=>pending.set(++id,done))
    browser.stdio[3].write(JSON.stringify({id,sessionId,method,params})+'\0')
    const msg=await reply
    assert(!msg.error && !msg.result.exceptionDetails,method)
    return msg.result
  }
  const {targetId}=await send('Target.createTarget',{url:'about:blank'})
  sessionId=(await send('Target.attachToTarget',{targetId,flatten:true})).sessionId
  const evaluate=async expression=>(await send('Runtime.evaluate',{expression,returnByValue:true})).result.value
  async function expect(expression) {
    for (let tries=0; tries<60; tries++) {
      if (await evaluate(expression)) return
      await delay(80)
    }
    assert.fail(expression)
  }
  async function key(key) {
    for (const type of ['keyDown','keyUp']) await send('Input.dispatchKeyEvent',{type,key,text:key==='Enter' && type==='keyDown'?'\r':'',windowsVirtualKeyCode:key==='Enter'?13:0})
  }
  async function viewport(width,height) {
    await send('Emulation.setDeviceMetricsOverride',{width,height,mobile:width<600,deviceScaleFactor:1})
    await expect(`innerWidth===${width} && document.documentElement.scrollWidth===innerWidth`)
  }
  async function capture(name) {
    if (!screenshots) return
    assert(await evaluate(`!location.hash && document.querySelector('#host').textContent==='localhost' && !/[a-f0-9]{48}/.test(document.body.innerText)`))
    const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true})
    writeFileSync(screenshots+'/'+name+'.png',Buffer.from(shot.data,'base64'),{flag:'wx',mode:0o600})
  }
  await send('Network.enable')
  await send('Network.setBlockedURLs',{urls:['*/node']}) // Keep host metadata out of evidence.
  await send('Page.navigate',{url:link})
  await expect(`!location.hash && document.querySelector('#lost')?.textContent.includes('8 MiB') && document.querySelector('.logline')`)
  await expect(`!document.querySelector('#screen b')`)
  await viewport(1280,900)
  await key('j'); await expect(`document.activeElement.classList.contains('row') && !document.querySelector('#lost').textContent`)
  await key('/'); await expect(`document.activeElement.id==='search'`); await key('Escape')
  await key('f'); await expect(`document.querySelectorAll('#members details').length===5 && document.querySelectorAll('#decisions details').length===2`)
  await expect(`document.querySelector('#member-bench .policy').textContent==='drained' && document.querySelector('#member-bench .tag').textContent==='ready' && document.querySelector('#alerts').textContent.includes('1 unconfirmed')`)
  await key('j'); await key('Enter'); await expect(`document.querySelector('#member-forge').open`)
  await capture('desktop')
  await key('j'); await key('j'); await key('Enter')
  await expect(`document.querySelector('#member-relay').open && document.querySelector('#member-relay').innerText.includes('marrow storage')`)
  await viewport(390,844); await capture('mobile')
  await send('Emulation.setTouchEmulationEnabled',{enabled:true})
  const point=await evaluate(`(() => {
    const row=document.querySelector('#member-relay summary');row.scrollIntoView({block:'center'})
    const rect=row.getBoundingClientRect();return {x:rect.left+16,y:rect.top+30}
  })()`)
  await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[point]})
  await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]})
  await expect(`!document.querySelector('#member-relay').open`)
  await viewport(320,700)
  await key('j'); await key('j'); await key('j'); await key('Enter')
  await expect(`document.querySelector('#decisions details').innerText.includes('marrow doctor')`)
  write('inventory.json',{})
  await expect(`document.querySelector('#asOf').textContent==='Invalid inventory' && !document.querySelector('.meter') && document.activeElement.closest('#decisions details[open]')`)
  const roster=readFileSync(home+'/fleet.json')
  write('fleet.json',{version:2,members:[]})
  await expect(`document.querySelector('#connection').textContent.includes('stale')`)
  writeFileSync(home+'/fleet.json',roster)
  await expect(`!document.querySelector('#connection').textContent`)
  await key('t'); await expect(`!document.querySelector('#taskView').hidden`); await viewport(320,700)
  await key('k'); await expect(`document.querySelector('#lost').innerText.includes('8 MiB')`)
  await capture('task')
  assert(!existsSync(home+'/contact'))
}

let server, browser
const timeout = setTimeout(()=>{browser?.kill();server?.kill()},30000)
try {
  if (screenshots) mkdirSync(screenshots,{mode:0o700})
  fixture()
  server=spawn(binary,['ui'],{env:{MARROW_HOME:home,PATH:tmp}})
  const output=createInterface({input:server.stdout})
  browser=spawn(chrome,['--headless','--disable-sync','--disable-background-networking','--disable-extensions',
    '--no-first-run','--use-mock-keychain','--remote-debugging-pipe','--user-data-dir='+tmp+'/profile',
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe']})
  let tested=false
  for await (const line of output) if (line.startsWith('http://127.0.0.1:')) { await drill(browser,line);tested=true;break }
  assert(tested)
  console.log('Dashboard browser drill passed: saved fleet, recovery, pressure, keyboard, 1280/390/320 px.')
} finally {
  clearTimeout(timeout)
  for (const child of [browser,server]) if (child?.pid && child.exitCode===null && !child.signalCode) {child.kill();await once(child,'exit')}
  rmSync(tmp,{recursive:true,force:true,maxRetries:4})
}
