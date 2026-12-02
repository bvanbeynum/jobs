import datetime
import os
import requests
import json
import pyodbc
import sys

def loadSQL():
	sql = {}
	sqlPath = "./scripts/datamover/sql"

	if os.path.exists(sqlPath):
		for file in os.listdir(sqlPath):
			with open(f"{ sqlPath }/{ file }", "r") as fileReader:
				sql[os.path.splitext(file)[0]] = fileReader.read()
	
	return sql

def logMessage(message):
	logTime = datetime.datetime.strftime(datetime.datetime.now(), "%Y-%m-%d %H:%M:%S")
	print(f"{logTime} - {message}")

def errorLogging(errorMessage):
	logMessage(errorMessage)
	try:
		logPayload = {
			"log": {
				"logTime": datetime.datetime.now().isoformat(),
				"logTypeId": "6a43b752ff0bb2f165b4692b",
				"message": errorMessage
			}
		}
		apiSession.post(f"{config['apiServer']}/sys/api/addlog", json=logPayload)
	except Exception as apiError:
		logMessage(f"Failed to log error to API: {apiError}")

def isBonusPointWin(winType):
	# Bonus points are awarded for Falls, Tech Falls, Major Decisions, Forfeits, Disqualifications, and Injury Defaults.
	if not winType:
		return False
	wt = winType.upper()
	if wt in ["F", "TF", "MD", "DQ", "FF", "DF", "INJ"]:
		return True
	for keyword in ["FALL", "TECH", "MAJOR", "FORFEIT", "DEFAULT", "INJURY", "DISQ", "DQ", "MD", "TF"]:
		if keyword in wt:
			return True
	return False

def formatDate(dateValue):
	# Formats date/datetime objects to ISO string with milliseconds and Z timezone suffix.
	if dateValue is None:
		return None
	if isinstance(dateValue, datetime.date) and not isinstance(dateValue, datetime.datetime):
		dateValue = datetime.datetime.combine(dateValue, datetime.time.min)
	return datetime.datetime.strftime(dateValue, "%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

def saveWrestlersBatch(wrestlersList, depth=0):
	# Declare errorCount as global to update the global error threshold tracking
	errorCount = 0
	if not wrestlersList:
		return True

	# Try posting to the bulk save endpoint with a timeout
	try:
		response = apiSession.post(f"{ millDBURL }/data/wrestler/bulk", json={ "wrestlers": wrestlersList }, timeout=300)
		statusCode = response.status_code
		responseText = response.text
	except Exception as apiException:
		statusCode = 504
		responseText = str(apiException)

	if statusCode >= 400:
		# If the server timed out or failed to process the request, and the batch is large enough,
		# split the batch in half and recursively retry to bypass gateway timeout limits.
		if len(wrestlersList) > 10 and (statusCode == 504 or "timeout" in responseText.lower() or statusCode == 502):
			midIndex = len(wrestlersList) // 2
			firstHalf = wrestlersList[:midIndex]
			secondHalf = wrestlersList[midIndex:]
			logMessage(f"	Gateway timeout/error on batch of { len(wrestlersList) } wrestlers. Retrying in two smaller chunks of { len(firstHalf) } and { len(secondHalf) }.")
			successFirst = saveWrestlersBatch(firstHalf, depth + 1)
			successSecond = saveWrestlersBatch(secondHalf, depth + 1)
			return successFirst and successSecond
		else:
			# If the batch cannot be split further or it's a non-transient error, log the failure.
			errorCount += 1
			errorLogging(f"Error bulk saving wrestlers (size { len(wrestlersList) }): { statusCode } - { responseText }")
			return False
	else:
		try:
			# Only log successes for sub-chunks (depth > 0) to keep normal output clean.
			if depth > 0:
				saveResult = response.json()
				matched = saveResult.get("matchedCount", 0)
				modified = saveResult.get("modifiedCount", 0)
				upserted = saveResult.get("upsertedCount", 0)
				inserted = saveResult.get("insertedCount", 0)
				logMessage(f"	Bulk save completed for chunk of { len(wrestlersList) }: { matched } matched, { modified } modified, { upserted } upserted, { inserted } inserted")
		except Exception as parseError:
			errorLogging()
			errorLogging(f"	Bulk save succeeded for chunk of { len(wrestlersList) }, but failed to parse response: { parseError }")
		return True

def saveWrestlerEventsBatch(wrestlerEventsList, depth=0):
	# Declare errorCount as global to update the global error threshold tracking
	errorCount = 0
	if not wrestlerEventsList:
		return True

	# Try posting to the bulk save endpoint with a timeout
	try:
		response = apiSession.post(f"{ millDBURL }/data/wrestlerevent/bulk", json={ "wrestlerevents": wrestlerEventsList }, timeout=300)
		statusCode = response.status_code
		responseText = response.text
	except Exception as apiException:
		statusCode = 504
		responseText = str(apiException)

	if statusCode >= 400:
		# If the server timed out or failed to process the request, and the batch is large enough,
		# split the batch in half and recursively retry to bypass gateway timeout limits.
		if len(wrestlerEventsList) > 10 and (statusCode == 504 or "timeout" in responseText.lower() or statusCode == 502):
			midIndex = len(wrestlerEventsList) // 2
			firstHalf = wrestlerEventsList[:midIndex]
			secondHalf = wrestlerEventsList[midIndex:]
			logMessage(f"	Gateway timeout/error on batch of { len(wrestlerEventsList) } wrestlerEvents. Retrying in two smaller chunks of { len(firstHalf) } and { len(secondHalf) }.")
			successFirst = saveWrestlerEventsBatch(firstHalf, depth + 1)
			successSecond = saveWrestlerEventsBatch(secondHalf, depth + 1)
			return successFirst and successSecond
		else:
			# If the batch cannot be split further or it's a non-transient error, log the failure.
			errorCount += 1
			errorLogging(f"	Error bulk saving wrestlerEvents (size { len(wrestlerEventsList) }): { statusCode } - { responseText }")
			return False
	else:
		try:
			# Only log successes for sub-chunks (depth > 0) to keep normal output clean.
			if depth > 0:
				saveResult = response.json()
				matched = saveResult.get("matchedCount", 0)
				modified = saveResult.get("modifiedCount", 0)
				upserted = saveResult.get("upsertedCount", 0)
				inserted = saveResult.get("insertedCount", 0)
				logMessage(f"	Bulk save completed for chunk of { len(wrestlerEventsList) }: { matched } matched, { modified } modified, { upserted } upserted, { inserted } inserted")
		except Exception as parseError:
			errorLogging()
			errorLogging(f"	Bulk save succeeded for chunk of { len(wrestlerEventsList) }, but failed to parse response: { parseError }")
		return True

def saveWrestlerRatingsBatch(wrestlerRatingsList, depth=0):
	# Declare errorCount as global to update the global error threshold tracking
	errorCount = 0
	if not wrestlerRatingsList:
		return True

	# Try posting to the bulk save endpoint with a timeout
	try:
		response = apiSession.post(f"{ millDBURL }/data/wrestlerrating/bulk", json={ "wrestlerratings": wrestlerRatingsList }, timeout=300)
		statusCode = response.status_code
		responseText = response.text
	except Exception as apiException:
		statusCode = 504
		responseText = str(apiException)

	if statusCode >= 400:
		# If the server timed out or failed to process the request, and the batch is large enough,
		# split the batch in half and recursively retry to bypass gateway timeout limits.
		if len(wrestlerRatingsList) > 10 and (statusCode == 504 or "timeout" in responseText.lower() or statusCode == 502):
			midIndex = len(wrestlerRatingsList) // 2
			firstHalf = wrestlerRatingsList[:midIndex]
			secondHalf = wrestlerRatingsList[midIndex:]
			logMessage(f"	Gateway timeout/error on batch of { len(wrestlerRatingsList) } wrestlerRatings. Retrying in two smaller chunks of { len(firstHalf) } and { len(secondHalf) }.")
			successFirst = saveWrestlerRatingsBatch(firstHalf, depth + 1)
			successSecond = saveWrestlerRatingsBatch(secondHalf, depth + 1)
			return successFirst and successSecond
		else:
			# If the batch cannot be split further or it's a non-transient error, log the failure.
			errorCount += 1
			errorLogging(f"	Error bulk saving wrestlerRatings (size { len(wrestlerRatingsList) }): { statusCode } - { responseText }")
			return False
	else:
		try:
			# Only log successes for sub-chunks (depth > 0) to keep normal output clean.
			if depth > 0:
				saveResult = response.json()
				matched = saveResult.get("matchedCount", 0)
				modified = saveResult.get("modifiedCount", 0)
				upserted = saveResult.get("upsertedCount", 0)
				inserted = saveResult.get("insertedCount", 0)
				logMessage(f"	Bulk save completed for chunk of { len(wrestlerRatingsList) }: { matched } matched, { modified } modified, { upserted } upserted, { inserted } inserted")
		except Exception as parseError:
			errorLogging()
			errorLogging(f"	Bulk save succeeded for chunk of { len(wrestlerRatingsList) }, but failed to parse response: { parseError }")
		return True

def saveEventsBatch(eventsList, depth=0):
	# Declare errorCount as global to update the global error threshold tracking
	errorCount = 0
	if not eventsList:
		return True

	# Try posting to the bulk save endpoint with a timeout
	try:
		response = apiSession.post(f"{ millDBURL }/data/event/bulk", json={ "events": eventsList }, timeout=300)
		statusCode = response.status_code
		responseText = response.text
	except Exception as apiException:
		statusCode = 504
		responseText = str(apiException)

	if statusCode >= 400:
		# If the server timed out or failed to process the request, and the batch is large enough,
		# split the batch in half and recursively retry to bypass gateway timeout limits.
		if len(eventsList) > 1 and (statusCode == 504 or "timeout" in responseText.lower() or statusCode == 502):
			midIndex = len(eventsList) // 2
			firstHalf = eventsList[:midIndex]
			secondHalf = eventsList[midIndex:]
			logMessage(f"	Gateway timeout/error on batch of { len(eventsList) } events. Retrying in two smaller chunks of { len(firstHalf) } and { len(secondHalf) }.")
			successFirst = saveEventsBatch(firstHalf, depth + 1)
			successSecond = saveEventsBatch(secondHalf, depth + 1)
			return successFirst and successSecond
		else:
			# If the batch cannot be split further or it's a non-transient error, log the failure.
			errorCount += 1
			errorLogging(f"	Error bulk saving events (size { len(eventsList) }): { statusCode } - { responseText }")
			return False
	else:
		try:
			# Only log successes for sub-chunks (depth > 0) to keep normal output clean.
			if depth > 0:
				saveResult = response.json()
				matched = saveResult.get("matchedCount", 0)
				modified = saveResult.get("modifiedCount", 0)
				upserted = saveResult.get("upsertedCount", 0)
				inserted = saveResult.get("insertedCount", 0)
				logMessage(f"	Bulk save completed for chunk of { len(eventsList) }: { matched } matched, { modified } modified, { upserted } upserted, { inserted } inserted")
		except Exception as parseError:
			errorLogging()
			errorLogging(f"	Bulk save succeeded for chunk of { len(eventsList) }, but failed to parse response: { parseError }")
		return True

logMessage(f"Setup")

with open("./scripts/config.json", "r") as reader:
	config = json.load(reader)

millDBURL = config["millServer"]
apiSession = requests.Session()
sql = loadSQL()

logMessage(f"	DB connect")

try:
	cn = pyodbc.connect(f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER={ config['database']['server'] };DATABASE={ config['database']['database'] };ENCRYPT=no;UID={ config['database']['user'] };PWD={ config['database']['password'] }", autocommit=True)
	cur = cn.cursor()
except pyodbc.Error as databaseError:
	errorLogging(f"Database connection failed: {databaseError}")
	sys.exit(1)

logMessage(f"----------- Process duplicates")

logMessage(f"	Get duplicates from mongo DB")

response = apiSession.get(f"{ millDBURL }/data/duplicate?status=pending")
duplicates = json.loads(response.text)["duplicates"]

if len(duplicates) > 0:
	logMessage(f"	Load duplicates")

	duplicateBatch = []
	for duplicate in duplicates:
		if duplicate["primary"] and duplicate["duplicates"] and len(duplicate["duplicates"]) > 0:
			for candidate in duplicate["duplicates"]:
				duplicateBatch.append((
					duplicate["primary"]["sqlId"],
					candidate["sqlId"]
				))

	cur.execute(sql["DuplicateCreate"])
	cur.executemany("insert #Duplicates (SaveWrestlerID, DuplicateWrestlerID) values (?, ?);", duplicateBatch)

	logMessage(f"	Process { len(duplicates) } wrestlers with { len(duplicateBatch) } duplicates")
	cur.execute(sql["DuplicateProcess"])

	logMessage(f"	Update the duplicates status")

	updateCount = 0
	errorCount = 0
	for duplicate in duplicates:
		duplicate["status"] = "complete"
		response = apiSession.post(f"{ millDBURL }/data/duplicate", json={ "duplicate": duplicate })
		if response.status_code >= 400:
			errorCount += 1
			errorLogging(f"	Error updating duplicate status: {response.status_code} - {response.text}")
		else:
			updateCount += 1

	logMessage(f"	Total { updateCount } duplicates updated and { errorCount } errors")

else:
	logMessage(f"	No duplicates to process")

logMessage(f"----------- Portal Event Sync")

modifiedTimespanDays = -2
modifiedThreshold = datetime.datetime.now() + datetime.timedelta(days=modifiedTimespanDays)

logMessage(f"	Get portal events from Mill")

response = apiSession.get(f"{ millDBURL }/data/event?eventsystem=WrestlingPortal&modifiedsince={ modifiedThreshold.isoformat() }")
portalEvents = json.loads(response.text)["events"]

if len(portalEvents) > 0:

	eventSaves = []
	for portalEvent in portalEvents:
		for match in portalEvent["matches"]:
			winner = [ wrestler for wrestler in match["wrestlers"] if wrestler["isWinner"] ][0] if len(match["wrestlers"]) > 0 else None
			loser = [ wrestler for wrestler in match["wrestlers"] if not wrestler["isWinner"] ][0] if len(match["wrestlers"]) > 0 else None

			match = (
				portalEvent.get("sqlId"),
				portalEvent.get("id"),
				portalEvent.get("name"),
				datetime.datetime.strptime(portalEvent.get("date"), "%Y-%m-%dT%H:%M:%S.%fZ").strftime("%Y-%m-%d %H:%M:%S"),
				portalEvent.get("location"),
				portalEvent.get("state"),
				match.get("matchSqlId"),
				match.get("division"),
				match.get("weightClass"),
				match.get("roundName"),
				match.get("winType"),
				match.get("sort"),
				winner.get("wrestlerSqlId"),
				winner.get("name"),
				winner.get("team"),
				winner.get("takedowns"),
				winner.get("escapes"),
				winner.get("nearfalls"),
				winner.get("reversals"),
				loser.get("wrestlerSqlId"),
				loser.get("name"),
				loser.get("team"),
				loser.get("takedowns"),
				loser.get("escapes"),
				loser.get("nearfalls"),
				loser.get("reversals")
			)

			eventSaves.append(match)

	logMessage(f"	Saving { len([ event for event in portalEvents if event["matches"] and len(event["matches"]) > 0 ]) } events and { len(eventSaves) } matches to SQL")

	cur.execute(sql["PortalEventCreate"])
	cur.executemany("""insert #WrestlingPortalMatches
	(EventID, SystemID, EventName, EventDate, EventAddress, EventState, MatchID, Division, WeightClass, RoundName, WinType, Sort, WinnerWrestlerID, WinnerName, WinnerTeam, WinnerTakedowns, WinnerEscapes, WinnerNearFalls, WinnerReversals, LoserWrestlerID, LoserName, LoserTeam, LoserTakedowns, LoserEscapes, LoserNearFalls, LoserReversals)
	values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);""", eventSaves)

	cur.execute(sql["PortalEventProcess"])
	cur.execute(sql["PortalEventGet"])
	sqlEvents = cur.fetchall()
	eventLookup = dict(sqlEvents)

	updateCount = 0
	for portalEvent in portalEvents:
		if not portalEvent["sqlId"] and portalEvent["id"] in eventLookup:
			portalEvent["sqlId"] = eventLookup[portalEvent["id"]]
			
			response = apiSession.post(f"{ millDBURL }/data/event", json={ "event": portalEvent })
			if response.status_code >= 400:
				errorCount += 1
				errorLogging(f"	Error saving portal event: {response.status_code} - {response.text}")
			else:
				updateCount += 1

	logMessage(f"	Total { updateCount } portal events updated")

else:
	logMessage(f"	No events to update")

logMessage(f"Delete old wrestlers")
logMessage(f"	Get wrestlers from Mill")

response = apiSession.get(f"{ millDBURL }/data/wrestler?select=sqlId")
mongoWrestlers = json.loads(response.text)["wrestlers"]

# Create a lookup dictionary for mongoWrestlers by sqlId
wrestlerLookup = {wrestler['sqlId']: wrestler['id'] for wrestler in mongoWrestlers}

if len(mongoWrestlers) > 0:
	logMessage(f"	Load mill wrestlers to stage")
	cur.execute(sql["WrestlerStageCreate"])
	cur.executemany("insert #WrestlerStage (WrestlerID, MongoID) values (?,?);", [ (wrestler["sqlId"],wrestler["id"]) for wrestler in mongoWrestlers ])
	cur.execute(sql["WrestlersMissing"])

	rowIndex = 0
	errorCount = 0

	for row in cur:
		response = apiSession.delete(f"{ millDBURL }/data/wrestler?id={ row.MongoID }")

		if response.status_code >= 400:
			errorCount += 1
			errorLogging(f"	Error deleting wrestler: {response.status_code} - {response.text}")

		if errorCount > 15:
			logMessage(f"	Too many errors ({ errorCount }). Exiting")
			break
		
		rowIndex += 1
		if rowIndex % 1000 == 0:
			logMessage(f"	{ rowIndex } wrestlers deleted")

	logMessage(f"	Total { rowIndex } wrestlers deleted")

logMessage(f"Process new and updated wrestlers")

modifiedTimespan = -2
eventTimespan = -730
offset = 0
batchSize = 1000  # Adjust batch size as needed
wrestlersCompleted = 0

wrestlersUpdated = []
newWrestlerIDs = set()
while True:
	cur.execute(sql["WrestlersLoad"], (modifiedTimespan, eventTimespan, offset, batchSize))
	wrestlersBatch = cur.fetchall()

	if not wrestlersBatch:
		break  # No more wrestlers to fetch

	wrestlersPayload = []
	for wrestlerRow in wrestlersBatch:
		wrestler = {
			"sqlId": wrestlerRow.WrestlerID,
			"name": wrestlerRow.WrestlerName,
			"rating": float(wrestlerRow.Rating) if wrestlerRow.Rating is not None else None,
			"deviation": float(wrestlerRow.Deviation) if wrestlerRow.Deviation is not None else None,
			"grade": wrestlerRow.Grade,
			"searchNames": json.loads(wrestlerRow.SearchNames) if wrestlerRow.SearchNames else json.loads([]),
			"searchTeams": json.loads(wrestlerRow.SearchTeams) if wrestlerRow.SearchTeams else json.loads([]),
			"states": json.loads(wrestlerRow.States) if wrestlerRow.States else json.loads([]),
			"lastTeam": wrestlerRow.LastTeamName,
			"lastEvent": { "name": wrestlerRow.LastEventName, "date": formatDate(wrestlerRow.LastEventDate), "state": wrestlerRow.LastEventState },
			"lastWeightClass": wrestlerRow.LastWeightClass,
			"schoolName": wrestlerRow.SchoolName,
			"schoolDivision": wrestlerRow.SchoolDivision,
			"schoolWeightClass": wrestlerRow.SchoolWeightClass
		}

		# Add id if a match is found in wrestlerLookup
		if wrestlerRow.WrestlerID in wrestlerLookup:
			wrestler["id"] = wrestlerLookup[wrestlerRow.WrestlerID]
		else:
			newWrestlerIDs.add(wrestlerRow.WrestlerID)

		wrestlersUpdated.append(wrestlerRow.WrestlerID)
		wrestlersPayload.append(wrestler)
	
	# Post current batch to the bulk save endpoint using retry/split logic
	saveWrestlersBatch(wrestlersPayload)
			
	wrestlersCompleted += len(wrestlersPayload)
	if wrestlersCompleted % 1000 == 0:
		logMessage(f"	{ wrestlersCompleted } wrestlers processed")
	offset += batchSize

logMessage(f"	Total { wrestlersCompleted } wrestlers processed")
logMessage(f"Process wrestler ratings")

offset = 0
batchSize = 500  # Adjust batch size as needed
wrestlersRatingsCompleted = 0

while True:
	wrestlerRatingBatchIDs = wrestlersUpdated[offset:offset + batchSize]

	if not wrestlerRatingBatchIDs or len(wrestlerRatingBatchIDs) == 0:
		break  # No more wrestlers to fetch

	# Batch load matches
	cur.execute(sql["WrestlerRatingsBatchCreate"])
	cur.executemany("insert #wrestlerRatingsBatch (WrestlerID) values (?);", [[wrestlerID] for wrestlerID in wrestlerRatingBatchIDs])
	cur.execute(sql["WrestlerRatingsBatchLoad"])
	ratingsBatch = cur.fetchall()

	wrestlerRatingsPayload = []
	for rating in ratingsBatch:
		wrestlerRatingsPayload.append({
			"wrestlerSqlId": rating.EventWrestlerID,
			"periodEndDate": formatDate(rating.PeriodEndDate),
			"rating": float(rating.Rating),
			"deviation": float(rating.Deviation)
		})

	# Post current batch to the bulk save endpoint using retry/split logic
	saveWrestlerRatingsBatch(wrestlerRatingsPayload)
	
	wrestlersRatingsCompleted += len(wrestlerRatingsPayload)
	logMessage(f"	{ len(wrestlerRatingsPayload) } wrestler ratings processed")

	offset += batchSize

logMessage(f"	Total { wrestlersRatingsCompleted } wrestler ratings processed")
logMessage(f"Process wrestler events")

fullEventSync = False
if fullEventSync:
	logMessage("\tFull wrestler event sync enabled (--full-events)")

offset = 0
batchSize = 500  # Adjust batch size as needed
wrestlersEventsCompleted = 0

while True:
	wrestlerEventBatchIDs = wrestlersUpdated[offset:offset + batchSize]

	if not wrestlerEventBatchIDs or len(wrestlerEventBatchIDs) == 0:
		break  # No more wrestlers to fetch

	# Batch load matches
	cur.execute(sql["WrestlerEventsBatchCreate"])
	cur.executemany(
		"insert #WrestlerEventsBatch (WrestlerID, FullSync) values (?, ?);",
		[(wrestlerID, 1 if (fullEventSync or wrestlerID in newWrestlerIDs) else 0) for wrestlerID in wrestlerEventBatchIDs]
	)
	cur.execute(sql["WrestlerEventsBatchLoad"], (modifiedTimespan,))
	matchesBatch = cur.fetchall()

	events = {}
	for matchRow in matchesBatch:
		eventKey = str(matchRow.EventID) + "|" + str(matchRow.WrestlerID)
		if eventKey not in events:
			events[eventKey] = {
				"wrestlerSqlId": matchRow.WrestlerID,
				"sqlId": matchRow.EventID,
				"eventSystem": matchRow.EventSystem,
				"systemId": matchRow.SystemID,
				"name": matchRow.EventName,
				"date": formatDate(matchRow.EventDate),
				"team": matchRow.TeamName,
				"division": matchRow.Division,
				"weightClass": matchRow.WeightClass,
				"locationState": matchRow.EventState,
				"seed": matchRow.Seed,
				"matches": []
			}

		events[eventKey]["matches"].append({
			"division": matchRow.Division,
			"weightClass": matchRow.WeightClass,
			"matchSqlId": matchRow.MatchSQLID,
			"round": matchRow.MatchRound,
			"videoUrl": matchRow.VideoURL,
			"vs": matchRow.OpponentName,
			"vsTeam": matchRow.OpponentTeamName,
			"vsSqlId": matchRow.OpponentID,
			"vsRating": float(matchRow.OpponentRating) if matchRow.OpponentRating is not None else None,
			"vsDeviation": float(matchRow.OpponentDeviation) if matchRow.OpponentDeviation is not None else None,
			"isWinner": matchRow.IsWinner,
			"winType": matchRow.WinType,
			"sort": matchRow.MatchSort,
			"takedowns": matchRow.Takedowns,
			"escapes": matchRow.Escapes,
			"nearfalls": matchRow.Nearfalls,
			"reversals": matchRow.Reversals
		})
	
	# Post current batch to the bulk save endpoint using retry/split logic
	wrestlerEventsPayload = list(events.values())
	saveWrestlerEventsBatch(wrestlerEventsPayload)
	
	wrestlersEventsCompleted += len(wrestlerEventsPayload)
	logMessage(f"	{ len(wrestlerEventsPayload) } wrestler events processed")

	offset += batchSize

logMessage(f"	Total { wrestlersEventsCompleted } wrestler events processed")
logMessage(f"Process Events")

today = datetime.datetime.now().date()
if today.month >= 9:
	year = today.year - 1
else:
	year = today.year - 2
seasonStartDate = datetime.date(year, 9, 1)

logMessage(f"	Get events from Mill")

response = apiSession.get(f"{ millDBURL }/data/event?eventsystem=Flo&select=sqlId")
mongoEvents = json.loads(response.text)["events"]

cur.execute(sql["EventsAllSeason"], (seasonStartDate))
eventIds = [eventRow.SqlID for eventRow in cur.fetchall()]

logMessage(f"	Delete missing events")

deletedEvents = 0
for mongoEvent in mongoEvents:
	if mongoEvent["sqlId"] not in eventIds:
		
		# Delete the event since it's not in the current list
		response = apiSession.delete(f"{ millDBURL }/data/event?id={ mongoEvent['id'] }")
		if response.status_code >= 400:
			errorLogging(f"Error deleting event: {response.status_code} - {response.text}")
		else:
			deletedEvents += 1

logMessage(f"	Deleted { deletedEvents } events")

eventsProcessed = 0
eventBatchSize = 50
maxMatchesPerPost = 2000
eventIds = []
modifiedTimespanDays = -2

logMessage(f"	Load events to mill")
cur.execute(sql["EventsLoad"], (seasonStartDate, modifiedTimespanDays))
allEventsRows = cur.fetchall()

for eventOffset in range(0, len(allEventsRows), eventBatchSize):
	eventsRows = allEventsRows[eventOffset:eventOffset + eventBatchSize]

	sqlIds = [eventRow.SqlID for eventRow in eventsRows]
	eventIds.extend(sqlIds)

	# Load matches for the batch using a temp table to avoid passing large parameter lists
	cur.execute(sql["EventBatchCreate"])
	cur.executemany("insert #EventBatch (EventID) values (?);", [[eventId] for eventId in sqlIds])
	
	cur.execute(sql["EventMatchesBatchLoad"])
	matchesRows = cur.fetchall()
	
	# Group matches by event to map them into their respective parents efficiently
	matchesByEvent = {}
	for matchRow in matchesRows:
		if matchRow.EventID not in matchesByEvent:
			matchesByEvent[matchRow.EventID] = []
		matchesByEvent[matchRow.EventID].append(matchRow)
		
	eventsPayload = []
	payloadMatchCount = 0
	for eventRow in eventsRows:
		matchesList = []
		eventMatches = matchesByEvent.get(eventRow.SqlID, [])
		
		# Collect ratings to compute the event average and check for upsets
		eventRatings = []
		upsetCount = 0
		
		for matchRow in eventMatches:
			winnerRating = float(matchRow.WinnerRating) if matchRow.WinnerRating is not None else None
			winnerDeviation = float(matchRow.WinnerDeviation) if matchRow.WinnerDeviation is not None else None
			loserRating = float(matchRow.LoserRating) if matchRow.LoserRating is not None else None
			loserDeviation = float(matchRow.LoserDeviation) if matchRow.LoserDeviation is not None else None
			
			if winnerRating is not None:
				eventRatings.append(winnerRating)
			if loserRating is not None:
				eventRatings.append(loserRating)
				
			isUpset = False
			if winnerRating is not None and loserRating is not None and loserRating > winnerRating:
				isUpset = True
				upsetCount += 1
				
			matchesList.append({
				"matchSqlId": matchRow.MatchSqlID,
				"division": matchRow.Division,
				"weightClass": matchRow.WeightClass,
				"roundName": matchRow.RoundName,
				"videoUrl": matchRow.VideoURL,
				"winType": matchRow.WinType,
				"isUpset": isUpset,
				"sort": matchRow.MatchSort,
				"wrestlers": [{
					"wrestlerSqlId": matchRow.WinnerWrestlerSqlID,
					"name": matchRow.WinnerName,
					"team": matchRow.WinnerTeam,
					"rating": winnerRating,
					"deviation": winnerDeviation,
					"seed": matchRow.WinnerSeed,
					"takedowns": matchRow.WinnerTakedowns,
					"escapes": matchRow.WinnerEscapes,
					"nearfalls": matchRow.WinnerNearfalls,
					"reversals": matchRow.WinnerReversals,
					"isWinner": True
				}, {
					"wrestlerSqlId": matchRow.LoserWrestlerSqlID,
					"name": matchRow.LoserName,
					"team": matchRow.LoserTeam,
					"rating": loserRating,
					"deviation": loserDeviation,
					"seed": matchRow.LoserSeed,
					"takedowns": matchRow.LoserTakedowns,
					"escapes": matchRow.LoserEscapes,
					"nearfalls": matchRow.LoserNearfalls,
					"reversals": matchRow.LoserReversals,
					"isWinner": False
				}]
			})
			
		eventSave = {
			"sqlId": eventRow.SqlID,
			"eventSystem": eventRow.EventSystem,
			"systemId": eventRow.SystemID,
			"eventType": eventRow.EventType,
			"name": eventRow.EventName,
			"date": formatDate(eventRow.EventDate),
			"endDate": formatDate(eventRow.EndDate),
			"location": eventRow.Location,
			"state": eventRow.EventState,
			"created": formatDate(eventRow.Created),
			"modified": formatDate(eventRow.Modified),
			"matches": matchesList
		}

		eventMatchCount = len(matchesList)
		if eventsPayload and (len(eventsPayload) >= eventBatchSize or payloadMatchCount + eventMatchCount > maxMatchesPerPost):
			saveEventsBatch(eventsPayload)
			eventsProcessed += len(eventsPayload)
			logMessage(f"	{ eventsProcessed } events processed")
			eventsPayload = []
			payloadMatchCount = 0

		eventsPayload.append(eventSave)
		payloadMatchCount += eventMatchCount

		if len(eventsPayload) >= eventBatchSize or payloadMatchCount >= maxMatchesPerPost:
			saveEventsBatch(eventsPayload)
			eventsProcessed += len(eventsPayload)
			logMessage(f"	{ eventsProcessed } events processed")
			eventsPayload = []
			payloadMatchCount = 0

	if eventsPayload:
		saveEventsBatch(eventsPayload)
		eventsProcessed += len(eventsPayload)
		logMessage(f"	{ eventsProcessed } events processed")

logMessage(f"	Total { eventsProcessed } events processed")

logMessage(f"Process schools")

response = apiSession.get(f"{ millDBURL }/data/school?select=sqlId")
mongoSchools = json.loads(response.text)["schools"]

# Create a lookup dictionary for mongoWrestlers by sqlId
schoolLookup = {school['sqlId']: school['id'] for school in mongoSchools}

cur.execute(sql["SchoolsGet"])
schools = cur.fetchall()

schoolsCompleted = 0

for school in schools:
	schoolSave = {
		"sqlId": school.SchoolID,
		"name": school.SchoolName,
		"classification": school.Classification,
		"region": school.Region,
		"lookupNames": json.loads(school.LookupNames) if school.LookupNames else []
	}
	
	# Add id if a match is found in wrestlerLookup
	if school.SchoolID in schoolLookup:
		schoolSave["id"] = schoolLookup[school.SchoolID]

	response = apiSession.post(f"{ millDBURL }/data/school", json={ "school": schoolSave })

	if response.status_code >= 400:
		errorCount += 1
		errorLogging(f"	Error saving school: {response.status_code} - {response.text}")
	
	schoolsCompleted += 1

logMessage(f"	Total { schoolsCompleted } schools processed")

cur.close()
cn.close()

logMessage(f"End")
