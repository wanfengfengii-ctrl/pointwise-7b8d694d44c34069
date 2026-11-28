from room.eligibility import require_play_permission
from room.receipts import PlayReceipt, find_receipt, insert_receipt, last_play_sequence
from protocol import Problem, atomic, text


def submit_play(db, order_id, request_id, ref, change_id=None):
    if change_id is not None:
        change_id = text(change_id)
    with atomic(db):
        receipt = find_receipt(db, order_id, request_id)
        if receipt is not None:
            if receipt.frame.ref != ref or receipt.change_id != change_id:
                raise Problem(409, 'play_request_conflict')
            return receipt
        frame = require_play_permission(db, order_id, ref, change_id)
        receipt = PlayReceipt(order_id, request_id, last_play_sequence(db, order_id) + 1, frame, change_id)
        insert_receipt(db, receipt)
        return receipt
