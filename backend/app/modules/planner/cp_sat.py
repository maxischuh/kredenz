"""Optional OR-Tools scheduling adapter; portable reference remains the default.

This adapter uses established interval/cumulative constraints. It records solver
status without logging private inputs. Safety/allergy checks remain independent.
"""
from collections import defaultdict
from dataclasses import dataclass
import math
from time import monotonic

from .schedule import Booking, Placement, ScheduleConflict, ScheduleResult, schedule as reference


@dataclass(frozen=True)
class SolverResult:
    schedule: ScheduleResult
    status: str
    time_limit_seconds: float


def schedule(steps, resources, cooks, *, bookings=(), cook_bookings=(), time_limit_seconds=5.0, validate=None):
    if isinstance(time_limit_seconds, bool) or not isinstance(time_limit_seconds, (int, float)) or not math.isfinite(time_limit_seconds) or not 0 < time_limit_seconds <= 60:
        raise ValueError('A positive solver time limit up to 60 seconds is required')
    # Share structural validation, never reference feasibility/search decisions.
    checked = reference(steps, resources, cooks, bookings=bookings, cook_bookings=cook_bookings, search_limit=1)
    if not steps or (checked.conflicts and checked.attempts == 0):
        return SolverResult(checked, 'INVALID_INPUT' if checked.conflicts else 'OPTIMAL', time_limit_seconds)
    calendar_work = sum(1+len(cook.windows) for cook in cooks)
    equipment_by_id = {row.id: row for row in resources}
    model_work = sum(1+calendar_work+sum(len(equipment_by_id[use.resource_id].windows or ()) for use in step.resources) for step in steps)
    if model_work > 100000:
        return SolverResult(ScheduleResult((), (ScheduleConflict('SEARCH_LIMIT', reason='CP_SAT_MODEL_SIZE'),), None, None, 0, False), 'MODEL_LIMIT', time_limit_seconds)
    try:
        from ortools.sat.python import cp_model
    except ImportError as error:
        raise RuntimeError('Install the optional solver extra to use CP-SAT') from error
    model = cp_model.CpModel()
    by_id = {row.id: row for row in steps}
    equipment = {row.id: row for row in resources}
    starts, ends, intervals = {}, {}, {}
    machine_intervals, machine_units, labor_intervals = defaultdict(list), defaultdict(list), defaultdict(list)
    assigned_cooks = {}

    def contain(start, end, windows, *, presence=None, name):
        if windows is None:
            return
        choices = []
        for index, window in enumerate(windows):
            selected = model.new_bool_var(name+':'+str(index))
            model.add(start >= window.start).only_enforce_if(selected)
            model.add(end <= window.end).only_enforce_if(selected)
            choices.append(selected)
        model.add(sum(choices) == (1 if presence is None else presence))

    for step in sorted(steps, key=lambda row: row.id):
        start = model.new_int_var(step.earliest_start, step.latest_end-step.duration, 'start:'+step.id)
        end = model.new_int_var(step.earliest_start+step.duration, step.latest_end, 'end:'+step.id)
        interval = model.new_interval_var(start, step.duration, end, 'step:'+step.id)
        starts[step.id], ends[step.id], intervals[step.id] = start, end, interval
        for use in step.resources:
            machine_intervals[use.resource_id].append(interval)
            machine_units[use.resource_id].append(use.units)
            contain(start, end, equipment[use.resource_id].windows, name='equipment:'+step.id+':'+use.resource_id)
        cook_choices = []
        for cook in sorted(cooks, key=lambda row: row.id):
            selected = model.new_bool_var('cook:'+step.id+':'+cook.id)
            assigned_cooks[(step.id, cook.id)] = selected
            cook_choices.append(selected)
            optional = model.new_optional_interval_var(start, step.duration, end, selected, 'labor:'+step.id+':'+cook.id)
            labor_intervals[cook.id].append(optional)
            contain(start, end, cook.windows, presence=selected, name='availability:'+step.id+':'+cook.id)
        model.add(sum(cook_choices) == step.active_cooks)
    for step in steps:
        for previous in step.predecessors:
            model.add(starts[step.id] >= ends[previous])
    for index, row in enumerate(bookings):
        fixed = model.new_fixed_size_interval_var(row.start, row.end-row.start, 'existing-equipment:'+str(index))
        machine_intervals[row.resource_id].append(fixed)
        machine_units[row.resource_id].append(row.units)
    for index, row in enumerate(cook_bookings):
        labor_intervals[row.resource_id].append(model.new_fixed_size_interval_var(row.start, row.end-row.start, 'existing-cook:'+str(index)))
    for id, rows in machine_intervals.items():
        if equipment[id].capacity == 1:
            model.add_no_overlap(rows)
        else:
            model.add_cumulative(rows, machine_units[id], equipment[id].capacity)
    for rows in labor_intervals.values():
        model.add_no_overlap(rows)
    # A redundant global labor bound strengthens propagation without treating
    # diners as interchangeable cooks or ignoring individual availability.
    model.add_cumulative(list(intervals.values()), [by_id[id].active_cooks for id in intervals], len(cooks))
    earliest = min(row.earliest_start for row in steps)
    latest = max(row.latest_end for row in steps)
    minimum = model.new_int_var(earliest, latest, 'earliest-step')
    maximum = model.new_int_var(earliest, latest, 'latest-step')
    model.add_min_equality(minimum, list(starts.values()))
    model.add_max_equality(maximum, list(ends.values()))
    model.minimize(maximum-minimum)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.log_search_progress = False
    started,validation_work,rejected_conflicts = monotonic(),0,set()
    while True:
        remaining = time_limit_seconds-(monotonic()-started)
        if remaining <= 0:
            conflict = ScheduleConflict('SEARCH_LIMIT',reason='CP_SAT_TIME_LIMIT')
            return SolverResult(ScheduleResult((),tuple(sorted(rejected_conflicts | {conflict})),None,None,0,False),'UNKNOWN',time_limit_seconds)
        solver.parameters.max_time_in_seconds = remaining
        status = solver.solve(model)
        name = solver.status_name(status)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            complete = status == cp_model.INFEASIBLE
            conflict = ScheduleConflict('TIME_WINDOW' if complete else 'SEARCH_LIMIT', reason='CP_SAT_'+name)
            return SolverResult(ScheduleResult((), tuple(sorted(rejected_conflicts | {conflict})), None, None, 0, complete), name, time_limit_seconds)
        placements = tuple(sorted((Placement(row.id, row.production_id, solver.value(starts[row.id]), solver.value(ends[row.id]),
                          tuple(sorted(cook.id for cook in cooks if solver.boolean_value(assigned_cooks[(row.id, cook.id)]))), row.resources)
                          for row in steps), key=lambda row: (row.start,row.end,row.step_id)))
        # Revalidate the actual returned placements using the same physical capacity
        # and cook booking rules, independently of solver variables/status.
        proposed_resources = tuple(Booking(use.resource_id,row.start,row.end,use.units,row.step_id) for row in placements for use in row.resources if row.start < row.end)
        proposed_cooks = tuple(Booking(id,row.start,row.end,1,row.step_id) for row in placements for id in row.cook_ids if row.start < row.end)
        verified = reference((), resources, cooks, bookings=tuple(bookings)+proposed_resources,
                             cook_bookings=tuple(cook_bookings)+proposed_cooks)
        if verified.conflicts:
            raise RuntimeError('CP-SAT returned a schedule that failed independent capacity validation')
        failed = validate(placements) if validate is not None else ()
        if failed:
            rejected_conflicts.update(failed)
            validation_work += len(placements)
            if validation_work >= 100000 or any(row.code == 'SEARCH_LIMIT' for row in failed):
                conflict = ScheduleConflict('SEARCH_LIMIT',reason='CP_SAT_VALIDATION_LIMIT')
                return SolverResult(ScheduleResult((),tuple(sorted(rejected_conflicts | {conflict})),None,None,0,False),'VALIDATION_LIMIT',time_limit_seconds)
            variables = [*starts.values(),*assigned_cooks.values()]
            model.add_forbidden_assignments(variables,[[solver.value(variable) for variable in variables]])
            continue
        result = ScheduleResult(placements, (), max(row.end for row in placements)-min(row.start for row in placements),
                                sum(by_id[row.step_id].duration*len(row.cook_ids) for row in placements), 0, status == cp_model.OPTIMAL)
        return SolverResult(result, name, time_limit_seconds)
