import requests
import pyodbc
import datetime
import time
import json
import os
import re
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
import smtplib
from difflib import SequenceMatcher
from urllib.parse import quote
from selenium import webdriver
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import WebDriverException

SCHEDULE_ACTION_FALLBACK = "7f8977e77d61bf3ee69afef6f79952a753c915195e"
BOUT_ACTION_FALLBACK = "7fb7c10b3001a179eb3a73cd8f28a782406211f244"
SCHEDULE_ROUTER_STATE_TREE = "%5B%22%22%2C%7B%22children%22%3A%5B%22events%22%2C%7B%22children%22%3A%5B%22(schedule)%22%2C%7B%22children%22%3A%5B%22__PAGE__%22%2C%7B%7D%2Cnull%2Cnull%2C0%5D%7D%2Cnull%2Cnull%2C4%5D%7D%2Cnull%2Cnull%2C8%5D%7D%2Cnull%2Cnull%2C24%5D"

def logMessage(message):
	logTime = datetime.datetime.strftime(datetime.datetime.now(), "%Y-%m-%d %H:%M:%S")
	print(f"{logTime} - {message}")

def errorLogging(errorMessage):
	logMessage(errorMessage)
	try:
		logPayload = {
			"log": {
				"logTime": datetime.datetime.now().isoformat(),
				"lotTypeId": "691e351ab7de6ab54ed121ae",
				"message": errorMessage
			}
		}
		requests.post(f"{ config["apiServer"] }/sys/api/addlog", json=logPayload)
	except Exception as apiError:
		logMessage(f"Failed to log error to API: {apiError}")

def loadSql():
	sql = {}
	sqlPath = "./scripts/eventloader/sql/"

	if os.path.exists(sqlPath):
		for file in os.listdir(sqlPath):
			with open(f"{ sqlPath }/{ file }", "r") as fileReader:
				sql[os.path.splitext(file)[0]] = fileReader.read()
	
	return sql

def getStateFromLocation(location):
	if not location or ',' not in location:
		return None
	parts = location.split(',')
	if len(parts) <= 1:
		return None
	state = parts[-1].strip()
	if len(state) != 2:
		return None
	return state

def getNameDiffHtml(string1, string2):
	string1 = string1.lower()
	string2 = string2.lower()
	
	matcher = SequenceMatcher(None, string1, string2)
	
	output1 = []
	output2 = []
	
	for tag, i1, i2, j1, j2 in matcher.get_opcodes():
		if tag == 'replace':
			output1.append(f'<span class="diff">{string1[i1:i2]}</span>')
			output2.append(f'<span class="diff">{string2[j1:j2]}</span>')
		elif tag == 'delete':
			output1.append(f'<span class="diff">{string1[i1:i2]}</span>')
		elif tag == 'insert':
			output2.append(f'<span class="diff">{string2[j1:j2]}</span>')
		elif tag == 'equal':
			output1.append(string1[i1:i2])
			output2.append(string2[j1:j2])
			
	return ''.join(output1), ''.join(output2)

def buildBracketsRouterStateTree(eventId):
	"""Build URL-encoded Next.js router state tree header for bracket Server Action calls."""
	tree = [
		"",
		{
			"children": [
				"events",
				{
					"children": [
						"(hub)",
						{
							"children": [
								["eventId", eventId, "d", None],
								{
									"children": [
										["tab", "brackets", "d", None],
										{"children": ["__PAGE__", {}, None, None, 0]},
										None,
										None,
										4
									],
									"rightRail": [
										"(__SLOT__)",
										{
											"children": [
												["segments", "brackets", "c", None],
												{"children": ["__PAGE__", {}, None, None, 0]},
												None,
												None,
												4
											]
										},
										None,
										None,
										8
									],
									"subHeader": [
										"(__SLOT__)",
										{
											"children": [
												["segments", "brackets", "c", None],
												{"children": ["__PAGE__", {}, None, None, 0]},
												None,
												None,
												4
											]
										},
										None,
										None,
										8
									]
								},
								None,
								None,
								8
							]
						},
						None,
						None,
						8
					]
				},
				None,
				None,
				8
			]
		},
		None,
		None,
		24
	]
	return quote(json.dumps(tree, separators=(",", ":")), safe="")

def createBrowserDriver(userAgent, initialUrl="https://www.flowrestling.org/robots.txt"):
	"""Initialize headless Chromium on a lightweight same-origin page to share its browser origin."""
	chromeOptions = Options()
	chromeOptions.add_argument("--headless=new")
	chromeOptions.add_argument("--no-sandbox")
	chromeOptions.add_argument("--disable-dev-shm-usage")
	chromeOptions.add_argument("--disable-gpu")
	chromeOptions.add_argument("--disable-extensions")
	chromeOptions.add_argument("--disable-background-networking")
	chromeOptions.add_argument("--disable-software-rasterizer")
	chromeOptions.add_argument("--blink-settings=imagesEnabled=false")
	chromeOptions.add_argument("--disable-features=TranslateUI")
	chromeOptions.add_argument(f"--user-agent={ userAgent }")
	chromeOptions.binary_location = "/usr/bin/chromium"

	service = ChromeService("/usr/bin/chromedriver")
	driver = webdriver.Chrome(service=service, options=chromeOptions)
	driver.set_page_load_timeout(60)
	driver.set_script_timeout(30)
	driver.get(initialUrl)
	time.sleep(1)
	return driver

def createBrowserSession(userAgent, initialUrl="https://www.flowrestling.org/robots.txt"):
	"""Create a mutable browser session container supporting transparent restarts."""
	return {
		"driver": createBrowserDriver(userAgent, initialUrl),
		"userAgent": userAgent,
		"initialUrl": initialUrl
	}

def closeBrowserSession(browserSession):
	"""Quit the active WebDriver safely without raising if the tab or browser already exited."""
	activeDriver = browserSession.get("driver")
	if activeDriver is not None:
		try:
			activeDriver.quit()
		except Exception:
			pass
		browserSession["driver"] = None

def restartBrowserSession(browserSession, reason):
	"""Restart the headless Chromium instance after a tab crash or dead session."""
	logMessage(f"Restarting browser session ({ reason }).")
	closeBrowserSession(browserSession)
	time.sleep(2)
	browserSession["driver"] = createBrowserDriver(browserSession["userAgent"], browserSession["initialUrl"])

def isBrowserCrashError(error):
	"""Return True when an exception indicates a crashed tab, dead session, or lost chromedriver."""
	if isinstance(error, WebDriverException):
		return True

	errorMessage = str(error).lower()
	crashIndicators = (
		"tab crashed",
		"invalid session id",
		"disconnected",
		"chrome not reachable",
		"target window already closed",
		"no such window",
		"session deleted",
		"unable to receive message from renderer",
		"max retries exceeded",
		"connection refused",
		"newconnectionerror",
		"remotedisconnected",
		"protocolerror",
		"connection aborted",
		"broken pipe"
	)
	return any(indicator in errorMessage for indicator in crashIndicators)

def browserFetch(browserSession, targetUrl, method="GET", headers=None, body=None, retries=3):
	"""Execute an in-browser fetch request with crash recovery and retries."""
	fetchScript = """
		var targetUrl = arguments[0];
		var method = arguments[1];
		var headers = arguments[2] || {};
		var body = arguments[3];
		var callback = arguments[arguments.length - 1];
		var fetchOptions = {
			method: method,
			headers: headers,
			credentials: "include"
		};
		if (body !== null && body !== undefined) {
			fetchOptions.body = body;
		}
		fetch(targetUrl, fetchOptions)
			.then(function(response) {
				return response.text().then(function(responseText) {
					callback({
						ok: response.ok,
						status: response.status,
						url: response.url,
						text: responseText,
						error: null
					});
				});
			})
			.catch(function(fetchError) {
				callback({
					ok: false,
					status: 0,
					url: targetUrl,
					text: "",
					error: String(fetchError)
				});
			});
	"""
	lastResult = {"ok": False, "status": 0, "url": targetUrl, "text": "", "error": "Unknown error"}
	for attempt in range(retries):
		if browserSession.get("driver") is None:
			try:
				restartBrowserSession(browserSession, "no active driver")
			except Exception as restartError:
				errorLogging(f"Failed to start browser session for { targetUrl }: { restartError }")
				return lastResult

		try:
			result = browserSession["driver"].execute_async_script(fetchScript, targetUrl, method, headers or {}, body)
		except Exception as scriptError:
			result = {"ok": False, "status": 0, "url": targetUrl, "text": "", "error": str(scriptError)}
			lastResult = result
			if isBrowserCrashError(scriptError) and attempt < retries - 1:
				crashReason = str(scriptError).splitlines()[0]
				try:
					restartBrowserSession(browserSession, crashReason)
				except Exception as restartError:
					errorLogging(f"Failed to restart browser session after crash ({ crashReason }): { restartError }")
					return lastResult
				continue

		lastResult = result
		statusCode = result.get("status", 0)
		hasError = result.get("error") is not None
		if not hasError and statusCode != 429 and statusCode < 500:
			return result

		if attempt < retries - 1:
			time.sleep(attempt * 2 + 2)

	return lastResult

def parseNextActionResponse(responseText):
	"""Parse Next.js Flight server action text response and return the decoded payload object."""
	if not responseText:
		return None

	responseLines = {}
	for line in responseText.splitlines():
		lineMatch = re.match(r"^([0-9a-f]+):(.*)$", line)
		if lineMatch:
			responseLines[lineMatch.group(1)] = lineMatch.group(2)

	targetId = "1"
	if "0" in responseLines:
		try:
			headerObj = json.loads(responseLines["0"])
			actionRef = headerObj.get("a")
			if isinstance(actionRef, str) and actionRef.startswith("$@"):
				targetId = actionRef[2:]
		except (ValueError, TypeError, AttributeError):
			pass

	if targetId not in responseLines:
		return None

	try:
		return json.loads(responseLines[targetId])
	except (ValueError, TypeError):
		return None

def discoverScheduleActionId(browserSession):
	"""Discover the active Next.js Server Action ID for fetchScheduleDays from /events chunks."""
	eventsResponse = browserFetch(browserSession, "https://www.flowrestling.org/events")
	chunkMatches = re.findall(r"/_next/static/chunks/[A-Za-z0-9._-]+\.js", eventsResponse.get("text", ""))
	chunkUrls = list(dict.fromkeys(chunkMatches))

	for chunkPath in chunkUrls:
		targetUrl = f"https://www.flowrestling.org{ chunkPath }" if chunkPath.startswith("/") else chunkPath
		chunkResponse = browserFetch(browserSession, targetUrl, retries=1)
		if chunkResponse.get("status") == 200:
			actionMatch = re.search(
				r'createServerReference\)\("([0-9a-f]+)"[^)]{0,120},"fetchScheduleDays"\)',
				chunkResponse.get("text", "")
			)
			if actionMatch:
				return actionMatch.group(1)

	logMessage(f"Warning: Could not dynamically discover fetchScheduleDays action ID; using fallback.")
	return SCHEDULE_ACTION_FALLBACK

def extractNextFlightText(htmlText):
	"""Extract and unescape concatenated Next.js __next_f payload strings from SSR HTML."""
	if not htmlText:
		return ""

	chunks = []
	for pushMatch in re.finditer(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', htmlText):
		try:
			chunks.append(json.loads(f'"{ pushMatch.group(1) }"'))
		except (ValueError, TypeError):
			pass
	return "".join(chunks)

def extractCanonicalSystemId(htmlText, fallbackEventId):
	"""Resolve numeric event SystemID from canonical link tag, falling back to fallbackEventId."""
	if not htmlText:
		return fallbackEventId

	for linkMatch in re.finditer(r"<link\b[^>]*>", htmlText, re.IGNORECASE):
		linkTag = linkMatch.group(0)
		if re.search(r'\brel=["\']canonical["\']', linkTag, re.IGNORECASE):
			hrefMatch = re.search(r'\bhref=["\']https://www\.flowrestling\.org/events/(\d+)(?:[-/"\'])', linkTag, re.IGNORECASE)
			if hrefMatch:
				return hrefMatch.group(1)
	return fallbackEventId

def parseEventBracketsPage(htmlText, fallbackEventId):
	"""Parse canonical ID, sponsorEventId, divisions/brackets, and bout detail action from brackets HTML."""
	canonicalSystemId = extractCanonicalSystemId(htmlText, fallbackEventId)
	flightText = extractNextFlightText(htmlText)

	flightLines = {}
	for line in flightText.splitlines():
		lineMatch = re.match(r"^([0-9a-f]+):(.*)$", line)
		if lineMatch:
			flightLines[lineMatch.group(1)] = lineMatch.group(2)

	sponsorMatch = re.search(r'"sponsorEventId":"([^"]+)"', flightText)
	sponsorEventId = sponsorMatch.group(1) if sponsorMatch else fallbackEventId

	divisionsData = None
	for line in flightText.splitlines():
		if '"bracketOptionsContent"' in line:
			divisionsIndex = line.find('"divisions":{')
			if divisionsIndex != -1:
				try:
					decoder = json.JSONDecoder()
					divisionsData, _ = decoder.raw_decode(line, divisionsIndex + len('"divisions":'))
				except (ValueError, TypeError):
					divisionsData = None
			break

	boutActionId = BOUT_ACTION_FALLBACK
	boutBoundEventId = sponsorEventId
	boutSiteContext = {"site": 2, "slug": "flowrestling", "gates": {}}

	loaderMatch = re.search(r'"detailLoaders":\{[^}]*"bout":"\$h([0-9a-f]+)"', flightText)
	if loaderMatch:
		actionRefId = loaderMatch.group(1)
		if actionRefId in flightLines:
			try:
				actionObj = json.loads(flightLines[actionRefId])
				if actionObj.get("id"):
					boutActionId = actionObj["id"]
				boundToken = actionObj.get("bound") or ""
				boundMatch = re.match(r"^\$@([0-9a-f]+)$", boundToken)
				if boundMatch and boundMatch.group(1) in flightLines:
					boundArray = json.loads(flightLines[boundMatch.group(1)])
					if isinstance(boundArray, list) and len(boundArray) >= 2:
						siteToken = boundArray[0]
						boutBoundEventId = boundArray[1]
						if isinstance(siteToken, str):
							siteMatch = re.match(r"^\$([0-9a-f]+):0$", siteToken)
							if siteMatch and siteMatch.group(1) in flightLines:
								siteArray = json.loads(flightLines[siteMatch.group(1)])
								if isinstance(siteArray, list) and len(siteArray) >= 1 and isinstance(siteArray[0], dict):
									boutSiteContext = siteArray[0]
			except (ValueError, TypeError, KeyError, IndexError):
				pass

	return {
		"canonicalSystemId": canonicalSystemId,
		"sponsorEventId": sponsorEventId,
		"divisionsData": divisionsData,
		"boutActionId": boutActionId,
		"boutBoundEventId": boutBoundEventId,
		"boutSiteContext": boutSiteContext
	}

def parseIsoDate(dateString, fallbackDate):
	"""Parse an ISO datetime or date string into a datetime.date, returning fallbackDate on failure."""
	if not dateString or not isinstance(dateString, str):
		return fallbackDate

	dateMatch = re.match(r"^(\d{4})-(\d{2})-(\d{2})", dateString.strip())
	if not dateMatch:
		return fallbackDate

	try:
		return datetime.date(int(dateMatch.group(1)), int(dateMatch.group(2)), int(dateMatch.group(3)))
	except ValueError:
		return fallbackDate





def fetchBracketMatchesAndSave(browserSession, cur, sql, apiUrls, eventRecord, pageHtml, dataModified, excludedEvents):
	"""Parse brackets/divisions, fetch bout details, and batch-load matches for one event."""
	eventId = eventRecord["eventId"]
	canonicalSystemId = eventRecord["canonicalSystemId"]
	floEventId = eventRecord["floEventId"]
	eventName = eventRecord["eventName"]
	startDateStr = eventRecord["startDateStr"]
	endDateStr = eventRecord["endDateStr"]
	eventAddress = eventRecord["eventAddress"]
	state = eventRecord["state"]
	dateStr = eventRecord["dateStr"]
	refreshEventId = eventRecord.get("refreshEventId")

	bracketsInfo = parseEventBracketsPage(pageHtml, floEventId)
	divisionsData = bracketsInfo["divisionsData"]
	bracketOptionsMap = (divisionsData or {}).get("bracketOptionsContent", {}).get("bracketOptions", {})
	hasBrackets = any(len(optionList) > 0 for optionList in bracketOptionsMap.values())

	if not divisionsData or not hasBrackets:
		# Skipping - no brackets
		cur.execute(sql["EventSave"], (canonicalSystemId, eventName, startDateStr, endDateStr, eventAddress, state, 1, 0))
		excludedEvents.add(canonicalSystemId)
		excludedEvents.add(floEventId)
		return dataModified

	logMessage(f"Fetching details for { eventName } on { dateStr }")

	if refreshEventId is not None:
		cur.execute(f"delete from EventMatch where EventID = { refreshEventId }")

	divisionMap = (divisionsData.get("divisionContent") or {}).get("divisions") or {}
	divisionItems = next(iter(divisionMap.values()), []) if len(divisionMap) > 0 else []
	if len(divisionItems) == 0:
		# If there are no divisions returned, load everything as one division
		combinedWeightClasses = [
			option
			for optionList in bracketOptionsMap.values()
			for option in optionList
		]
		divisions = [{
			"name": "",
			"weightClasses": combinedWeightClasses
		}]
	else:
		divisions = [{
			"id": division["divisionId"],
			"name": division["text"],
			"weightClasses": bracketOptionsMap.get(division["divisionId"], [])
		} for division in divisionItems]

	sponsorEventId = bracketsInfo["sponsorEventId"]
	boutActionId = bracketsInfo["boutActionId"]
	boutBoundEventId = bracketsInfo["boutBoundEventId"]
	boutSiteContext = bracketsInfo["boutSiteContext"]
	bracketsRouterStateTree = buildBracketsRouterStateTree(sponsorEventId)

	batchLoad = []
	divisionCount = 0
	weightClassCount = 0
	matchCount = 0

	for division in divisions:
		wrestlers = {}
		divisionName = division["name"]
		divisionCount += 1

		for weightClass in division["weightClasses"]:
			if weightClass.get("isDisabled"):
				continue

			weightClassCount += 1
			weightClassName = weightClass["text"]
			bracketId = weightClass["bracketId"]

			resultsUrl = apiUrls["base"] + apiUrls["bracket"].format(systemId=sponsorEventId, bracketId=bracketId)
			resultsResponse = browserFetch(browserSession, resultsUrl)

			if resultsResponse.get("status") != 200:
				errorLogging(f"Error fetching event { eventName }, division { divisionName }, weight class { weightClassName }. Status code: { resultsResponse.get('status', 'N/A') }")
				continue

			try:
				resultsData = json.loads(resultsResponse["text"])
			except (ValueError, TypeError) as parseError:
				errorLogging(f"Error parsing bracket JSON for { eventName }, division { divisionName }, weight class { weightClassName }: { parseError }")
				continue

			boutsList = resultsData.get("bouts") or []
			if len(boutsList) == 0:
				continue

			for matchIndex, match in enumerate(boutsList):
				winTypeRaw = match.get("winType") or ""
				topParticipant = match.get("top")
				bottomParticipant = match.get("bottom")

				if match.get("state") == "bye" \
					or re.search("bye", winTypeRaw, re.I) \
					or not topParticipant \
					or topParticipant.get("name") is None \
					or not bottomParticipant \
					or bottomParticipant.get("name") is None:
					continue

				matchCount += 1

				athlete1Id = str(topParticipant["id"]).replace("'", "''")
				athlete1Name = (topParticipant.get("name") or "").replace("'", "''").replace('"', '').replace("\\", "")
				athlete1Team = (topParticipant.get("team") or "").replace("'", "''").replace('"', '').replace("\\", "")
				athlete1Winner = 1 if topParticipant.get("winner", False) else 0
				athlete1Seed = topParticipant.get("seed")
				athlete1Score = topParticipant.get("score")
				if topParticipant.get("grade") and athlete1Id not in wrestlers:
					wrestlers.setdefault(athlete1Id, { "grade": topParticipant["grade"] })

				athlete2Id = str(bottomParticipant["id"]).replace("'", "''")
				athlete2Name = (bottomParticipant.get("name") or "").replace("'", "''").replace('"', '').replace("\\", "")
				athlete2Team = (bottomParticipant.get("team") or "").replace("'", "''").replace('"', '').replace("\\", "")
				athlete2Winner = 1 if bottomParticipant.get("winner", False) else 0
				athlete2Seed = bottomParticipant.get("seed")
				athlete2Score = bottomParticipant.get("score")
				if bottomParticipant.get("grade") and athlete2Id not in wrestlers:
					wrestlers.setdefault(athlete2Id, { "grade": bottomParticipant["grade"] })

				matchId = str(match["id"]).replace("'", "''")
				winType = winTypeRaw.replace("'", "''")
				matchRound = (match.get("roundName") or "").replace("'", "''")
				matchVideoUrl = (match.get("boutVideoUrl") or "").replace("'", "''")
				matchNumberValue = match.get("matchNumber")
				sort = matchNumberValue if matchNumberValue and str.isnumeric(str(matchNumberValue)) else (matchIndex + 1)

				boutDetailUrl = apiUrls["base"] + apiUrls["boutDetail"].format(systemId=sponsorEventId, bracketId=bracketId)
				boutHeaders = {
					"accept": "text/x-component",
					"content-type": "text/plain;charset=UTF-8",
					"next-action": boutActionId,
					"next-router-state-tree": bracketsRouterStateTree
				}
				boutPayload = json.dumps([boutSiteContext, boutBoundEventId, matchId, True])
				boutResponse = browserFetch(browserSession, boutDetailUrl, method="POST", headers=boutHeaders, body=boutPayload)
				time.sleep(1)

				athlete1Actions = { "takedowns": None, "escapes": None, "nearfalls": None, "reversals": None }
				athlete2Actions = { "takedowns": None, "escapes": None, "nearfalls": None, "reversals": None }

				bracketData = parseNextActionResponse(boutResponse["text"]) if boutResponse.get("status") == 200 else None
				if bracketData is not None:
					# Set the wrestler's grade only once
					if athlete1Id not in wrestlers or athlete2Id not in wrestlers:
						if bracketData.get("topAthlete") and bracketData["topAthlete"].get("grade") and bracketData["topAthlete"]["grade"].get("name"):
							wrestlers.setdefault(athlete1Id, { "grade": bracketData["topAthlete"]["grade"]["name"] })

						if bracketData.get("bottomAthlete") and bracketData["bottomAthlete"].get("grade") and bracketData["bottomAthlete"]["grade"].get("name"):
							wrestlers.setdefault(athlete2Id, { "grade": bracketData["bottomAthlete"]["grade"]["name"] })

					# Get the actions for the match
					if bracketData.get("transcript") and len(bracketData["transcript"]) > 0:
						athlete1Actions = { "takedowns": 0, "escapes": 0, "nearfalls": 0, "reversals": 0 }
						athlete2Actions = { "takedowns": 0, "escapes": 0, "nearfalls": 0, "reversals": 0 }

						for action in bracketData["transcript"]:
							wrestler = None
							actionType = None
							if action.get("bottomEventParticipantEntry") is not None and action["bottomEventParticipantEntry"].get("entryTypeId") is not None:
								wrestler = athlete2Actions
								actionType = action["bottomEventParticipantEntry"]["entryTypeId"].lower()
							elif action.get("topEventParticipantEntry") is not None and action["topEventParticipantEntry"].get("entryTypeId") is not None:
								wrestler = athlete1Actions
								actionType = action["topEventParticipantEntry"]["entryTypeId"].lower()

							if actionType is None:
								continue

							if "takedown" in actionType:
								wrestler["takedowns"] += 1
							elif "escape" in actionType:
								wrestler["escapes"] += 1
							elif "near-fall" in actionType:
								wrestler["nearfalls"] += 1
							elif "reversal" in actionType:
								wrestler["reversals"] += 1

				escapedDivision = divisionName.replace("'", "''")
				escapedWeightClass = weightClassName.replace("'", "''")
				athlete1Grade = (wrestlers.get(athlete1Id, {}).get("grade") or "").replace("'", "''")
				athlete2Grade = (wrestlers.get(athlete2Id, {}).get("grade") or "").replace("'", "''")
				athlete1Takedowns = "null" if athlete1Actions["takedowns"] is None else athlete1Actions["takedowns"]
				athlete1Escapes = "null" if athlete1Actions["escapes"] is None else athlete1Actions["escapes"]
				athlete1NearFalls = "null" if athlete1Actions["nearfalls"] is None else athlete1Actions["nearfalls"]
				athlete1Reversals = "null" if athlete1Actions["reversals"] is None else athlete1Actions["reversals"]
				athlete2Takedowns = "null" if athlete2Actions["takedowns"] is None else athlete2Actions["takedowns"]
				athlete2Escapes = "null" if athlete2Actions["escapes"] is None else athlete2Actions["escapes"]
				athlete2NearFalls = "null" if athlete2Actions["nearfalls"] is None else athlete2Actions["nearfalls"]
				athlete2Reversals = "null" if athlete2Actions["reversals"] is None else athlete2Actions["reversals"]

				insertString = (
					f"('{ matchId }', { eventId }, '{ escapedDivision }', '{ escapedWeightClass }', '{ matchRound }', '{ winType }', '{ matchVideoUrl }'"
					f", '{ athlete1Id }', '{ athlete1Name }', '{ athlete1Team }', { athlete1Winner }, '{ athlete1Seed }', '{ athlete1Score }', '{ athlete1Grade }'"
					f", { athlete1Takedowns }, { athlete1Escapes }, { athlete1NearFalls }, { athlete1Reversals }"
					f", '{ athlete2Id }', '{ athlete2Name }', '{ athlete2Team }', { athlete2Winner }, '{ athlete2Seed }', '{ athlete2Score }', '{ athlete2Grade }'"
					f", { athlete2Takedowns }, { athlete2Escapes }, { athlete2NearFalls }, { athlete2Reversals }"
					f", { sort })"
				)

				batchLoad.append(insertString)

	logMessage(f"From Flo: { divisionCount } divisions, { weightClassCount } weight classes, { matchCount } matches for { eventName }")

	try:
		# Create the batch load
		if len(batchLoad) > 0:
			cur.execute(sql["LoadBatchCreate"])

			for batchStart in range(0, len(batchLoad), 500):
				batch = batchLoad[batchStart:batchStart + 500]
				insertSql = (
					"insert #MatchStage (SystemID, EventID, DivisionName, WeightClassName, MatchRound, WinType, VideoURL"
					", Wrestler1SystemID, Wrestler1Name, Wrestler1Team, Wrestler1IsWinner, Wrestler1Seed, Wrestler1Score, Wrestler1Grade"
					", Wrestler1Takedowns, Wrestler1Escapes, Wrestler1NearFalls, Wrestler1Reversals"
					", Wrestler2SystemID, Wrestler2Name, Wrestler2Team, Wrestler2IsWinner, Wrestler2Seed, Wrestler2Score, Wrestler2Grade"
					", Wrestler2Takedowns, Wrestler2Escapes, Wrestler2NearFalls, Wrestler2Reversals"
					", Sort) values " + ", ".join(batch)
				)

				cur.execute(insertSql)

			# Process all the updates
			cur.execute(sql["LoadBatchProcess"])
			dataModified = True

			logMessage(f"DB Load { len(batchLoad) } matches for { eventName }")

		cur.execute(sql["EventSave"], (canonicalSystemId, eventName, startDateStr, endDateStr, eventAddress, state, 1, 0))
		excludedEvents.add(canonicalSystemId)
		excludedEvents.add(floEventId)
	except Exception as error:
		errorLogging(f"DB save error: event { eventName }. Error: { error }")

	return dataModified





# *************************** Script Start ***************************


logMessage(f"Starting FloWrestling scraper.")

with open("./scripts/config.json", "r") as reader:
	config = json.load(reader)

cn = pyodbc.connect(f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER={ config["database"]["server"] };DATABASE={ config["database"]["database"] };ENCRYPT=no;UID={ config["database"]["user"] };PWD={ config["database"]["password"] }", autocommit=True)
cur = cn.cursor()

sql = loadSql()

apiUrls = {
	"base": "https://www.flowrestling.org",
	"schedule": "/events?date={dateStr}",
	"eventInfo": "/events/{systemId}/information",
	"eventBrackets": "/events/{systemId}/brackets",
	"bracket": "/api/flowrestling/event-hub/{systemId}/brackets-compact/{bracketId}",
	"boutDetail": "/events/{systemId}/brackets?bracket={bracketId}"
}

today = datetime.date.today()
startDate = today - datetime.timedelta(weeks=2)
endDate = today + datetime.timedelta(weeks=8)
dataModified = True
states = ["SC", "NC", "GA", "TN"]
loadEventsData = []

cur.execute(sql["ExcludedGet"], (startDate, endDate))
excludedEvents = set(str(row.SystemID) for row in cur.fetchall())

loadEvents = []
if loadEvents and len(loadEvents) > 0:
	cur.execute("select EventID = ID, EventDate, EndDate, SystemID, EventName, EventAddress, EventState from Event where ID in (" + ",".join(map(str, loadEvents)) + ")")
	loadEventsData = cur.fetchall()
	if loadEventsData and len(loadEventsData) > 0:
		excludedEvents = set()

browserSession = createBrowserSession(config["userAgent"])
try:
	processedFloEventIds = set()

	if loadEventsData and len(loadEventsData) > 0:
		for refreshEvent in loadEventsData:
			floEventId = str(refreshEvent.SystemID)
			dayDate = refreshEvent.EventDate
			eventStartDate = refreshEvent.EventDate
			eventEndDate = refreshEvent.EndDate or eventStartDate
			startDateStr = eventStartDate.strftime("%Y-%m-%d")
			endDateStr = eventEndDate.strftime("%Y-%m-%d")
			dateStr = dayDate.strftime("%Y-%m-%d")
			eventName = refreshEvent.EventName
			eventAddress = refreshEvent.EventAddress or ""
			state = refreshEvent.EventState
			isFutureEvent = (dayDate >= datetime.date.today()) or (eventEndDate and eventEndDate > datetime.date.today())

			if dataModified and dayDate <= datetime.date.today():
				# Update Wrestler Name Lookup
				cur.execute(sql["WrestlerLookupCreate"])
				dataModified = False

			targetPath = apiUrls["eventInfo"].format(systemId=floEventId) if isFutureEvent else apiUrls["eventBrackets"].format(systemId=floEventId)
			pageResponse = browserFetch(browserSession, apiUrls["base"] + targetPath)
			time.sleep(1)

			if pageResponse.get("status") != 200:
				errorLogging(f"Error fetching page for { floEventId }. Status code: { pageResponse.get('status', 'N/A') }")
				continue

			canonicalSystemId = extractCanonicalSystemId(pageResponse["text"], floEventId)
			cur.execute(sql["EventSave"], (canonicalSystemId, eventName, startDateStr, endDateStr, eventAddress, state, 0, 0))
			eventId = cur.fetchone()[0]

			if isFutureEvent:
				continue

			dataModified = fetchBracketMatchesAndSave(
				browserSession,
				cur,
				sql,
				apiUrls,
				{
					"eventId": eventId,
					"canonicalSystemId": canonicalSystemId,
					"floEventId": floEventId,
					"eventName": eventName,
					"startDateStr": startDateStr,
					"endDateStr": endDateStr,
					"eventAddress": eventAddress,
					"state": state,
					"dateStr": dateStr,
					"refreshEventId": refreshEvent.EventID
				},
				pageResponse["text"],
				dataModified,
				excludedEvents
			)
	else:
		scheduleActionId = discoverScheduleActionId(browserSession)
		logMessage(f"Discovered schedule action ID: { scheduleActionId }")

		for state in states:
			cursorDate = startDate

			while cursorDate <= endDate:
				dateStr = cursorDate.strftime("%Y-%m-%d")
				scheduleUrl = apiUrls["base"] + apiUrls["schedule"].format(dateStr=dateStr)
				scheduleHeaders = {
					"accept": "text/x-component",
					"content-type": "text/plain;charset=UTF-8",
					"next-action": scheduleActionId,
					"next-router-state-tree": SCHEDULE_ROUTER_STATE_TREE
				}
				schedulePayload = json.dumps([
					dateStr,
					{
						"streamingOnFlo": False,
						"location": {
							"kind": "state",
							"state": f"29US{ state }00000000000"
						},
						"filters": [],
						"navigationId": "$undefined"
					}
				])

				scheduleResponse = browserFetch(browserSession, scheduleUrl, method="POST", headers=scheduleHeaders, body=schedulePayload)
				time.sleep(1)

				if scheduleResponse.get("status") != 200:
					errorLogging(f"Error fetching events for { dateStr } in { state }. Status code: { scheduleResponse.get('status', 'N/A') }")
					cursorDate += datetime.timedelta(days=1)
					continue

				scheduleResult = parseNextActionResponse(scheduleResponse["text"])
				if scheduleResult is None:
					errorLogging(f"Error parsing events for { dateStr } in { state }.")
					cursorDate += datetime.timedelta(days=1)
					continue

				reachedEndDate = False
				for dayEntry in scheduleResult.get("days") or []:
					dayDate = parseIsoDate(dayEntry.get("date"), cursorDate)
					if dayDate > endDate:
						reachedEndDate = True
						break

					dayDateStr = dayDate.strftime("%Y-%m-%d")
					if dataModified and dayDate <= datetime.date.today():
						# Update Wrestler Name Lookup
						cur.execute(sql["WrestlerLookupCreate"])
						dataModified = False

					for event in dayEntry.get("events") or []:
						floEventId = event.get("id")
						if not floEventId or floEventId in processedFloEventIds or floEventId in excludedEvents:
							continue
						processedFloEventIds.add(floEventId)

						eventName = event.get("name") or ""
						locationObj = event.get("location") or {}
						eventAddress = (locationObj.get("venueName") or locationObj.get("city") or "").strip()

						eventStartDate = parseIsoDate(event.get("eventStartDate") or event.get("startTime"), dayDate)
						eventEndDate = parseIsoDate(event.get("eventEndDate"), eventStartDate)
						startDateStr = eventStartDate.strftime("%Y-%m-%d")
						endDateStr = eventEndDate.strftime("%Y-%m-%d")
						isFutureEvent = (dayDate >= datetime.date.today()) or (eventEndDate and eventEndDate > datetime.date.today())

						targetPath = apiUrls["eventInfo"].format(systemId=floEventId) if isFutureEvent else apiUrls["eventBrackets"].format(systemId=floEventId)
						pageResponse = browserFetch(browserSession, apiUrls["base"] + targetPath)
						time.sleep(1)

						if pageResponse.get("status") != 200:
							errorLogging(f"Error fetching page for { floEventId }. Status code: { pageResponse.get('status', 'N/A') }")
							continue

						canonicalSystemId = extractCanonicalSystemId(pageResponse["text"], floEventId)
						if canonicalSystemId in excludedEvents:
							# Excluded or completed event
							continue

						# Update the event details
						cur.execute(sql["EventSave"], (canonicalSystemId, eventName, startDateStr, endDateStr, eventAddress, state, 0, 0))
						eventId = cur.fetchone()[0]

						if isFutureEvent:
							# In the future
							continue

						dataModified = fetchBracketMatchesAndSave(
							browserSession,
							cur,
							sql,
							apiUrls,
							{
								"eventId": eventId,
								"canonicalSystemId": canonicalSystemId,
								"floEventId": floEventId,
								"eventName": eventName,
								"startDateStr": startDateStr,
								"endDateStr": endDateStr,
								"eventAddress": eventAddress,
								"state": state,
								"dateStr": dayDateStr
							},
							pageResponse["text"],
							dataModified,
							excludedEvents
						)

				if not reachedEndDate and scheduleResult.get("hasMore") and scheduleResult.get("nextCursor"):
					nextDate = parseIsoDate(scheduleResult["nextCursor"], None)
					if nextDate is None or nextDate <= cursorDate:
						break
					cursorDate = nextDate
				else:
					break
finally:
	closeBrowserSession(browserSession)

logMessage(f"---------- FloWrestling scraper finished.")

logMessage(f"Process Name Updates.")
cur.execute(sql["ProcessWrestlerNames"])

logMessage(f"Process Team Duplicates.")
cur.execute(sql["ProcessTeamDups"])

# Stop this for offseason
if False:

	logMessage(f"Email new wrestlers.")

	cur.execute(sql["GetNewWrestlers"])
	newWrestlers = cur.fetchall()

	if len(newWrestlers) > 0:

		with open("./scripts/eventloader/newwrestlertemplate.html", "r") as reader:
			htmlTemplate = reader.read()

		rows = []
		wrestlerGroups = {}
		for wrestler in newWrestlers:
			if wrestler.MatchGroupID not in wrestlerGroups:
				wrestlerGroups[wrestler.MatchGroupID] = []
			wrestlerGroups[wrestler.MatchGroupID].append(wrestler)

		lastMatchGroupId = None
		groupCounter = 0
		for index, wrestler in enumerate(newWrestlers):
			
			if wrestler.MatchGroupID != lastMatchGroupId:
				groupCounter += 1
				lastMatchGroupId = wrestler.MatchGroupID

			rowClass = []
			if groupCounter % 2 != 0:
				rowClass.append("odd-group")
			
			# Check if the group has more than one wrestler
			if len(wrestlerGroups[wrestler.MatchGroupID]) > 1:
				rowClass.append("group-row")
				
			# Check if it's the last wrestler in the group
			isLastInGroup = (index == len(newWrestlers) - 1) or (newWrestlers[index+1].MatchGroupID != wrestler.MatchGroupID)
			if isLastInGroup:
				rowClass.append("group-end")

			classString = f'class="{" ".join(rowClass)}"' if rowClass else ""

			existingWrestlerHtml, newWrestlerHtml = getNameDiffHtml(wrestler.ExistingWrestler, wrestler.NewWrestler)
			
			addDateStr = wrestler.AddDate.strftime("%m/%d/%Y") if wrestler.AddDate else ""

			script = f"insert into #dedup (saveid, dupid) values({wrestler.ExistingID},{wrestler.NewID});"

			row = f"""
			<tr {classString}>
				<td><input type="checkbox" class="wrestler-checkbox"></td>
				<td>{wrestler.ExistingID}</td>
				<td>{wrestler.NewID}</td>
				<td>{existingWrestlerHtml}</td>
				<td>{newWrestlerHtml}</td>
				<td class="team-col">{wrestler.MatchedTeams}</td>
				<td>{addDateStr}</td>
				<td class="script-cell">{script}</td>
			</tr>
			"""
			rows.append(row)

		htmlBody = htmlTemplate.replace("<NewEmailData>", "\n".join(rows))

		msg = MIMEMultipart()
		msg["From"] = "wrestlingfortmill@gmail.com"
		msg["To"] = "maildrop444@gmail.com"
		msg["Subject"] = "New Wrestler Report - " + datetime.datetime.now().strftime("%Y-%m-%d")

		msg.attach(MIMEText("New wrestler report is attached.", "plain"))

		attachment = MIMEApplication(htmlBody, _subtype="html")
		attachment.add_header("Content-Disposition", "attachment", filename="newWrestlerReport.html")
		msg.attach(attachment)

		try:
			with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
				smtp.login("wrestlingfortmill@gmail.com", config["googleAppPassword"])
				smtp.send_message(msg)

			logMessage(f"Email sent successfully.")
		except Exception as e:
			errorLogging(f"Failed to send email. Error: {e}")

	else:
		logMessage(f"No new wrestlers found.")

logMessage(f"---------- Complete.")
