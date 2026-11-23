from datetime import datetime


def is_open(schedule, moment: datetime) -> bool:
    """Открыт ли пункт в момент moment (локальное время пункта).

    schedule — интервалы PointSchedule. Интервал с closes <= opens идёт через
    полночь: например, Пт 20:00–02:00 значит «открыт в пятницу с 20:00 и в
    субботу до 02:00».
    """
    weekday, now = moment.weekday(), moment.time()
    previous_day = (weekday - 1) % 7
    for interval in schedule:
        if interval.opens < interval.closes:
            if interval.weekday == weekday and interval.opens <= now < interval.closes:
                return True
        else:
            if interval.weekday == weekday and now >= interval.opens:
                return True
            if interval.weekday == previous_day and now < interval.closes:
                return True
    return False
