let selectedId = "";

window.onload = function () {

    loadCurrentShift();
    loadSemester();
    loadFaculty().then(() => loadSubjects());
    loadRooms();
    loadTimetable();

    document.getElementById("department").addEventListener("change", function () {

        loadSemester();
        loadSubjects();

    });

    document.getElementById("semester").addEventListener("change", function () {

        loadSubjects();

    });

    document.getElementById("subject").addEventListener("change", selectSubjectFaculty);

    document.getElementById("search").addEventListener("keyup", searchTimetable);
    document.getElementById("timetableTable").addEventListener("click", event => {
        const row = event.target.closest("tr[data-row]");
        if (row) selectTimetable(...JSON.parse(row.dataset.row));
    });

};


function loadCurrentShift() {

    fetch("/get_admin_shift")

        .then(res => res.json())

        .then(data => {

            if (data.success) {

                document.getElementById("currentShift").innerText =
                    data.shift;

            }

            else {

                window.location.href = "/select_shift";

            }

        })

        .catch(error => {

            console.log("Shift Error:", error);

        });

}


function loadSemester(){

    let dept = document.getElementById("department").value;

    let semester = document.getElementById("semester");

    semester.innerHTML = "";

    if(dept=="BCA1"){

        semester.innerHTML += `
            <option value="1">Semester 1</option>
            <option value="2">Semester 2</option>
        `;

    }

    else if(dept=="BCA2"){

        semester.innerHTML += `
            <option value="3">Semester 3</option>
            <option value="4">Semester 4</option>
        `;

    }

    else if(dept=="BCA3"){

        semester.innerHTML += `
            <option value="5">Semester 5</option>
            <option value="6">Semester 6</option>
        `;

    }

    else if(dept=="MCA1"){

        semester.innerHTML += `
            <option value="1">Semester 1</option>
            <option value="2">Semester 2</option>
        `;

    }

    else if(dept=="MCA2"){

        semester.innerHTML += `
            <option value="3">Semester 3</option>
            <option value="4">Semester 4</option>
        `;

    }

}


function loadSubjects() {

    let department =
        document.getElementById("department").value;

    let semester =
        document.getElementById("semester").value;

    let subject =
        document.getElementById("subject");

    subject.innerHTML =
        "<option value=''>Select Subject</option>";

    if (department === "" || semester === "") {
        return;
    }

    return fetch("/get_subject")

    .then(res => res.json())

    .then(data => {

        console.log("Selected Department:", department);
        console.log("Selected Semester:", semester);
        console.log("Subject Data:", data);

        data.forEach(function(s) {

            /*
             * IMPORTANT:
             * Do NOT convert MCA1 -> MCA
             * Do NOT convert BCA1 -> BCA
             *
             * Database values should match exactly.
             */

            if (
                String(s.department).trim().toUpperCase() ===
                String(department).trim().toUpperCase()
                &&
                String(s.semester).trim() ===
                String(semester).trim()
            ) {

                const assignedFacultyId = s.faculty_id == null ? "" : String(s.faculty_id);
                subject.innerHTML += `
                    <option value="${escapeHtml(s.subject_id)}" data-faculty-id="${escapeHtml(assignedFacultyId)}">
                        ${escapeHtml(s.subject_code)} - ${escapeHtml(s.subject_name)}
                    </option>
                `;

            }

        });
        selectSubjectFaculty();

    })

    .catch(error => {

        console.error(
            "Error loading subjects:",
            error
        );

    });

}

function loadFaculty() {

    return fetch("/get_teaching_faculty")
        .then(res => res.json())
        .then(data => {

            window.availableFaculty = data;
            let faculty = document.getElementById("faculty");

            faculty.innerHTML = "<option value=''>Select Faculty</option>";

            data.forEach(f => {

                faculty.innerHTML += `
                <option value="${f.faculty_id}">
                    ${escapeHtml(f.faculty_name)}
                </option>
                `;

            });

        });
}

function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    }[ch]));
}

function selectSubjectFaculty() {
    const option = document.getElementById("subject").selectedOptions[0];
    const facultyId = option?.dataset.facultyId || "";
    const facultySelect = document.getElementById("faculty");
    if (facultyId && [...facultySelect.options].some(o => o.value === facultyId)) {
        facultySelect.value = facultyId;
    } else {
        facultySelect.value = "";
    }
}


function loadRooms() {

    fetch("/get_room")
        .then(res => res.json())
        .then(data => {

            let room = document.getElementById("room");

            room.innerHTML = "<option value=''>Select Room</option>";

            data.forEach(r => {

                room.innerHTML += `
                <option value="${r.room_id}">
                    ${escapeHtml(r.room_number)}
                </option>
                `;

            });

        });

}


const romanDays = {
    1: "I",
    2: "II",
    3: "III",
    4: "IV",
    5: "V",
    6: "VI"
};

function loadTimetable() {

    fetch("/get_timetable")

        .then(res => res.json())

        .then(data => {

            let table = "";

            data.forEach(t => {

                let faculty = t.faculty_id || "";
                let room = t.room_id || "";

                table += `
                    <tr data-row='${escapeHtml(JSON.stringify([t.timetable_id,t.department,t.semester,t.shift,t.day_order,t.period_no,t.subject_id,faculty,room]))}' style="cursor:pointer;">

                        <!-- <td>
                            ${t.timetable_id}
                        </td> -->

                        <td>
                            ${escapeHtml(t.department)}
                        </td>

                        <td>
                            ${escapeHtml(t.semester)}
                        </td>

                        <td>
                            ${romanDays[Number(t.day_order)]}
                        </td>

                        <td>
                            ${t.period_no}
                        </td>

                        <td>
                            <strong>
                                ${escapeHtml(t.subject_code)}
                            </strong>

                            <br>

                            ${escapeHtml(t.subject_name)}
                        </td>

                        <td>
                            ${escapeHtml(t.faculty_name || "")}
                        </td>

                        <td>
                            ${escapeHtml(t.room_number || "")}
                        </td>

                    </tr>
                `;

            });

            document.getElementById("timetableTable").innerHTML = table;

        })

        .catch(error => {

            console.log("Timetable Error:", error);

        });

}


function saveTimetable() {

    let faculty = document.getElementById("faculty").value;
    let room = document.getElementById("room").value;

    if (faculty === "") {
        faculty = null;
    }

    if (room === "") {
        room = null;
    }

    fetch("/add_timetable", {

        method: "POST",

        headers: {
            "Content-Type": "application/json"
        },

        body: JSON.stringify({

            department: document.getElementById("department").value,
            semester: document.getElementById("semester").value,
            day_order: document.getElementById("day_order").value,
            period_no: document.getElementById("period_no").value,
            subject_id: document.getElementById("subject").value,
            faculty_id: faculty,
            room_id: room

        })

    })

        .then(async res => {
            const data = await res.json();
            alert(data.message || "Unable to save timetable.");
            if (!res.ok) return;
            loadTimetable();
            clearForm();
        })

        .catch(error => {

            console.log("Save Error:", error);

        });

}


async function selectTimetable(
    id,
    dept,
    sem,
    shift,
    day,
    period,
    subject,
    faculty,
    room
) {

    selectedId = id;

    console.log("Selected Timetable ID:", selectedId);

    document.getElementById("department").value = dept;

    loadSemester();

    document.getElementById("semester").value = sem;

    // Wait until subjects are loaded
    await loadSubjects();

    document.getElementById("day_order").value = day;

    document.getElementById("period_no").value = period;

    document.getElementById("subject").value = subject;

    document.getElementById("faculty").value = faculty;

    document.getElementById("room").value = room;

}


function updateTimetable() {

    if (selectedId == "") {

        alert("Select timetable");

        return;

    }


    let faculty = document.getElementById("faculty").value;

    let room = document.getElementById("room").value;


    // Convert empty values to null
    if (faculty === "") {

        faculty = null;

    }

    if (room === "") {

        room = null;

    }


    fetch("/update_timetable/" + selectedId, {

        method: "PUT",

        headers: {

            "Content-Type": "application/json"

        },

        body: JSON.stringify({

            department:
                document.getElementById("department").value,

            semester:
                document.getElementById("semester").value,

            day_order:
                document.getElementById("day_order").value,

            period_no:
                document.getElementById("period_no").value,

            subject_id:
                document.getElementById("subject").value,

            faculty_id:
                faculty,

            room_id:
                room

        })

    })

    .then(async res => {
        const data = await res.json();
        alert(data.message || "Unable to update timetable.");
        if (!res.ok) return;
        loadTimetable();
        clearForm();
    })

    .catch(error => {

        console.log("Update Error:", error);

    });

}


async function deleteTimetable() {

    const id = String(selectedId || "").trim();

    if (!/^\d+$/.test(id)) {
        alert("Please select a valid timetable entry.");
        return;
    }

    const confirmed = window.confirm(
        `Are you sure you want to delete timetable entry ${id}?`
    );

    if (!confirmed) {
        return;
    }

    try {

        const response = await fetch(
            "/delete_timetable/" + encodeURIComponent(id),
            {
                method: "DELETE",
                headers: {
                    "Accept": "application/json"
                }
            }
        );

        const data = await response.json().catch(() => ({}));

        if (!response.ok) {
            alert(data.message || "Unable to delete timetable entry.");
            return;
        }

        alert(data.message || "Timetable Deleted Successfully");

        loadTimetable();
        clearForm();

    } catch (error) {

        console.error("Delete Timetable Error:", error);

        alert("Network error. Timetable entry was not confirmed as deleted.");

    }
}


function clearForm() {

    selectedId = "";

    document.getElementById("department").selectedIndex = 0;

    loadSemester();

    loadSubjects();

    document.getElementById("day_order").selectedIndex = 0;
    document.getElementById("period_no").selectedIndex = 0;
    document.getElementById("faculty").selectedIndex = 0;
    document.getElementById("room").selectedIndex = 0;

}


function searchTimetable() {

    let value = document.getElementById("search").value.toLowerCase().trim();

    let rows = document.querySelectorAll("#timetableTable tr");

    rows.forEach(function (row) {

        row.style.display = row.innerText.toLowerCase().includes(value)
            ? ""
            : "none";

    });

}
