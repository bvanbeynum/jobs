set nocount on;

declare @StartDate date;
declare @TimespanDays int;

set @StartDate = ?;
set @TimespanDays = ?;

declare @CutoffDate datetime = dateadd(day, @TimespanDays, getdate());

if object_id('tempdb..#ModifiedEventIDs') is not null
	drop table #ModifiedEventIDs;

select	EventID = Event.ID
into	#ModifiedEventIDs
from	Event
where	Event.ModifiedDate >= @CutoffDate
		and Event.EventDate >= @StartDate
		and Event.EventSystem <> 'WrestlingPortal'
		and Event.IsExcluded = 0
union
select	EventID = EventMatch.EventID
from	EventMatch
where	EventMatch.ModifiedDate >= @CutoffDate
union
select	EventID = EventMatch.EventID
from	EventWrestlerMatch
join	EventMatch
on		EventWrestlerMatch.EventMatchID = EventMatch.ID
where	EventWrestlerMatch.ModifiedDate >= @CutoffDate
option (recompile);

create clustered index ix_ModifiedEventIDs on #ModifiedEventIDs (EventID);

select	SqlID = Event.ID
		, EventSystem = Event.EventSystem
		, SystemID = Event.SystemID
		, EventType = Event.EventType
		, EventName = Event.EventName
		, EventDate = Event.EventDate
		, EndDate = Event.EndDate
		, Location = Event.EventAddress
		, EventState = Event.EventState
		, Created = Event.InsertDate
		, Modified = Event.ModifiedDate
from	#ModifiedEventIDs ModifiedEvents
join	Event
on		ModifiedEvents.EventID = Event.ID
where	Event.EventSystem <> 'WrestlingPortal'
		and Event.IsExcluded = 0
		and Event.EventDate >= @StartDate
		and (
			Event.EventDate > getdate()
			or exists (
				select	1
				from	EventMatch
				where	EventMatch.EventID = Event.ID
			)
		)
order by
		Event.ID
option (recompile);

set nocount off;